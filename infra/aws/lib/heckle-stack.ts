import * as path from "node:path";
import {
  Duration,
  RemovalPolicy,
  SecretValue,
  Stack,
  type StackProps,
  CfnOutput,
  aws_cloudfront as cloudfront,
  aws_cloudfront_origins as origins,
  aws_ec2 as ec2,
  aws_ecr_assets as ecrAssets,
  aws_ecs as ecs,
  aws_elasticache as elasticache,
  aws_elasticloadbalancingv2 as elbv2,
  aws_iam as iam,
  aws_logs as logs,
  aws_rds as rds,
  aws_s3 as s3,
  aws_secretsmanager as secretsmanager,
} from "aws-cdk-lib";
import type { Construct } from "constructs";

export interface HeckleConfig {
  /** Amplify Gen 3 backend URL: the JWT issuer and audience. */
  authIssuer: string;
  /** The web app's origin, e.g. https://production.getheckled.amplify.app. */
  webOrigin: string;
  /** Model ids of the chosen provider. Never defaulted in code. */
  fastModel: string;
  smartModel: string;
  telephonyMode: "simulated" | "twilio";
  billingDefaultPlan: "free" | "pro" | "team";
  /** bedrock: the task role calls Bedrock. openai: any OpenAI-compatible API, with its key in heckle/llm-api-key. */
  llmProvider: "bedrock" | "openai";
  llmBaseUrl: string;
  /** Extra request fields for the openai provider, as JSON objects. */
  llmFastOptions: string;
  llmSmartOptions: string;
}

const ORIGIN_HEADER = "X-Origin-Verify";
const API_PORT = 8000;

export class HeckleStack extends Stack {
  constructor(scope: Construct, id: string, config: HeckleConfig, props?: StackProps) {
    super(scope, id, props);

    // --- Network: public subnets for tasks (no NAT), isolated subnets for data.
    const vpc = new ec2.Vpc(this, "Vpc", {
      maxAzs: 2,
      natGateways: 0,
      subnetConfiguration: [
        { name: "public", subnetType: ec2.SubnetType.PUBLIC, cidrMask: 24 },
        { name: "data", subnetType: ec2.SubnetType.PRIVATE_ISOLATED, cidrMask: 24 },
      ],
    });

    const albSg = new ec2.SecurityGroup(this, "AlbSg", { vpc, description: "ALB: CloudFront only" });
    const cloudfrontPrefixList = ec2.PrefixList.fromLookup(this, "CloudFrontOrigins", {
      prefixListName: "com.amazonaws.global.cloudfront.origin-facing",
    });
    albSg.addIngressRule(ec2.Peer.prefixList(cloudfrontPrefixList.prefixListId), ec2.Port.tcp(80), "CloudFront");

    const tasksSg = new ec2.SecurityGroup(this, "TasksSg", { vpc, description: "Heckle ECS tasks" });
    tasksSg.addIngressRule(albSg, ec2.Port.tcp(API_PORT), "ALB to API");

    const dbSg = new ec2.SecurityGroup(this, "DbSg", { vpc, description: "Postgres", allowAllOutbound: false });
    dbSg.addIngressRule(tasksSg, ec2.Port.tcp(5432), "Tasks to Postgres");

    const redisSg = new ec2.SecurityGroup(this, "RedisSg", { vpc, description: "Valkey", allowAllOutbound: false });
    redisSg.addIngressRule(tasksSg, ec2.Port.tcp(6379), "Tasks to Valkey");

    // --- Postgres (RDS).
    const db = new rds.DatabaseInstance(this, "Db", {
      engine: rds.DatabaseInstanceEngine.postgres({ version: rds.PostgresEngineVersion.VER_16 }),
      instanceType: ec2.InstanceType.of(ec2.InstanceClass.T4G, ec2.InstanceSize.MICRO),
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_ISOLATED },
      securityGroups: [dbSg],
      credentials: rds.Credentials.fromGeneratedSecret("heckle", { secretName: "heckle/db" }),
      databaseName: "heckle",
      allocatedStorage: 20,
      maxAllocatedStorage: 50,
      storageEncrypted: true,
      multiAz: false,
      publiclyAccessible: false,
      backupRetention: Duration.days(3),
      deletionProtection: true,
      removalPolicy: RemovalPolicy.SNAPSHOT,
    });

    // --- Valkey (job queue for arq). noeviction keeps queued jobs.
    const redisSubnets = new elasticache.CfnSubnetGroup(this, "RedisSubnets", {
      description: "Heckle Valkey",
      subnetIds: vpc.isolatedSubnets.map((s) => s.subnetId),
    });
    const redisParams = new elasticache.CfnParameterGroup(this, "RedisParams", {
      cacheParameterGroupFamily: "valkey8",
      description: "Heckle: never evict queued jobs",
      properties: { "maxmemory-policy": "noeviction" },
    });
    const redis = new elasticache.CfnReplicationGroup(this, "Redis", {
      replicationGroupDescription: "Heckle job queue",
      engine: "valkey",
      engineVersion: "8.0",
      cacheNodeType: "cache.t4g.micro",
      numCacheClusters: 1,
      automaticFailoverEnabled: false,
      cacheSubnetGroupName: redisSubnets.ref,
      cacheParameterGroupName: redisParams.ref,
      securityGroupIds: [redisSg.securityGroupId],
      transitEncryptionEnabled: false,
      atRestEncryptionEnabled: true,
    });
    const redisUrl = `redis://${redis.attrPrimaryEndPointAddress}:${redis.attrPrimaryEndPointPort}/0`;

    // --- Recordings (private S3, presigned playback from the web origin).
    const recordings = new s3.Bucket(this, "Recordings", {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      removalPolicy: RemovalPolicy.RETAIN,
      cors: [
        {
          allowedOrigins: [config.webOrigin],
          allowedMethods: [s3.HttpMethods.GET, s3.HttpMethods.HEAD],
          allowedHeaders: ["Range"],
          exposedHeaders: ["Accept-Ranges", "Content-Length", "Content-Range", "ETag"],
          maxAge: 3600,
        },
      ],
    });

    // --- Secrets. Generated once; Twilio values are filled in by hand when telephony goes live.
    const pepper = new secretsmanager.Secret(this, "ApiKeyPepper", {
      secretName: "heckle/api-key-pepper",
      generateSecretString: { passwordLength: 64, excludePunctuation: true },
      removalPolicy: RemovalPolicy.RETAIN,
    });
    const relaySecret = new secretsmanager.Secret(this, "RelayTokenSecret", {
      secretName: "heckle/relay-token-secret",
      generateSecretString: { passwordLength: 64, excludePunctuation: true },
    });
    const originSecret = new secretsmanager.Secret(this, "OriginVerify", {
      secretName: "heckle/origin-verify",
      generateSecretString: { passwordLength: 48, excludePunctuation: true },
    });
    const twilio = new secretsmanager.Secret(this, "Twilio", {
      secretName: "heckle/twilio",
      description: "Fill TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_CALLER_ID, then redeploy with telephonyMode=twilio",
      secretObjectValue: {
        TWILIO_ACCOUNT_SID: SecretValue.unsafePlainText("unset"),
        TWILIO_AUTH_TOKEN: SecretValue.unsafePlainText("unset"),
        TWILIO_CALLER_ID: SecretValue.unsafePlainText("unset"),
      },
      removalPolicy: RemovalPolicy.RETAIN,
    });

    const llmKey = new secretsmanager.Secret(this, "LlmApiKey", {
      secretName: "heckle/llm-api-key",
      description: "API key of the model provider, used when the stack is deployed with llmProvider=openai",
      secretStringValue: SecretValue.unsafePlainText("unset"),
      removalPolicy: RemovalPolicy.RETAIN,
    });

    // --- Load balancer: only CloudFront, and only with the origin secret header.
    const alb = new elbv2.ApplicationLoadBalancer(this, "Alb", {
      vpc,
      internetFacing: true,
      securityGroup: albSg,
      idleTimeout: Duration.seconds(300),
      vpcSubnets: { subnetType: ec2.SubnetType.PUBLIC },
    });
    const listener = alb.addListener("Http", {
      port: 80,
      open: false,
      defaultAction: elbv2.ListenerAction.fixedResponse(403, { contentType: "text/plain", messageBody: "Forbidden" }),
    });

    // --- CloudFront: HTTPS + WSS in front of the ALB, no caching.
    const distribution = new cloudfront.Distribution(this, "Api", {
      comment: "Heckle API",
      priceClass: cloudfront.PriceClass.PRICE_CLASS_ALL,
      defaultBehavior: {
        origin: new origins.HttpOrigin(alb.loadBalancerDnsName, {
          protocolPolicy: cloudfront.OriginProtocolPolicy.HTTP_ONLY,
          customHeaders: { [ORIGIN_HEADER]: originSecret.secretValue.unsafeUnwrap() },
          readTimeout: Duration.seconds(60),
          keepaliveTimeout: Duration.seconds(60),
        }),
        allowedMethods: cloudfront.AllowedMethods.ALLOW_ALL,
        cachePolicy: cloudfront.CachePolicy.CACHING_DISABLED,
        originRequestPolicy: cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
        viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
        compress: true,
      },
    });
    const apiHost = distribution.distributionDomainName;

    // --- ECS.
    const cluster = new ecs.Cluster(this, "Cluster", { vpc, clusterName: "heckle" });
    const image = ecs.ContainerImage.fromDockerImageAsset(
      new ecrAssets.DockerImageAsset(this, "ApiImage", {
        directory: path.join(__dirname, "..", "..", "..", "apps", "api"),
        platform: ecrAssets.Platform.LINUX_AMD64,
      }),
    );

    const taskRole = new iam.Role(this, "TaskRole", { assumedBy: new iam.ServicePrincipal("ecs-tasks.amazonaws.com") });
    recordings.grantReadWrite(taskRole);
    recordings.grantDelete(taskRole);
    taskRole.addToPolicy(
      new iam.PolicyStatement({
        actions: ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
        resources: [
          "arn:aws:bedrock:*::foundation-model/*",
          `arn:aws:bedrock:*:${this.account}:inference-profile/*`,
          "arn:aws:bedrock:*::inference-profile/*",
        ],
      }),
    );
    taskRole.addToPolicy(
      new iam.PolicyStatement({
        actions: ["bedrock:ListFoundationModels", "bedrock:ListInferenceProfiles"],
        resources: ["*"],
      }),
    );

    const environment: Record<string, string> = {
      ENVIRONMENT: "production",
      AWS_REGION: this.region,
      LLM_PROVIDER: config.llmProvider,
      LLM_BASE_URL: config.llmBaseUrl,
      LLM_FAST_OPTIONS: config.llmFastOptions,
      LLM_SMART_OPTIONS: config.llmSmartOptions,
      LLM_FAST_MODEL: config.fastModel,
      LLM_SMART_MODEL: config.smartModel,
      AUTH_ISSUER: config.authIssuer,
      PUBLIC_BASE_URL: `https://${apiHost}`,
      GATEWAY_PUBLIC_WSS: `wss://${apiHost}`,
      PUBLIC_WEB_URL: config.webOrigin,
      CORS_ORIGINS: JSON.stringify([config.webOrigin]),
      RECORDINGS_BUCKET: recordings.bucketName,
      REDIS_URL: redisUrl,
      TELEPHONY_MODE: config.telephonyMode,
      BILLING_DEFAULT_PLAN: config.billingDefaultPlan,
    };
    const secrets: Record<string, ecs.Secret> = {
      DB_SECRET: ecs.Secret.fromSecretsManager(db.secret!),
      API_KEY_PEPPER: ecs.Secret.fromSecretsManager(pepper),
      RELAY_TOKEN_SECRET: ecs.Secret.fromSecretsManager(relaySecret),
    };
    if (config.llmProvider === "openai") {
      secrets.LLM_API_KEY = ecs.Secret.fromSecretsManager(llmKey);
    }
    if (config.telephonyMode === "twilio") {
      for (const key of ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_CALLER_ID"]) {
        secrets[key] = ecs.Secret.fromSecretsManager(twilio, key);
      }
    }

    const service = (name: string, command: string, cpu: number, memoryLimitMiB: number, extraEnv: Record<string, string> = {}) => {
      const task = new ecs.FargateTaskDefinition(this, `${name}Task`, {
        cpu,
        memoryLimitMiB,
        taskRole,
        runtimePlatform: { cpuArchitecture: ecs.CpuArchitecture.X86_64, operatingSystemFamily: ecs.OperatingSystemFamily.LINUX },
      });
      const container = task.addContainer(name, {
        image,
        command: [command],
        environment: { ...environment, ...extraEnv },
        secrets,
        logging: ecs.LogDrivers.awsLogs({
          streamPrefix: name,
          logGroup: new logs.LogGroup(this, `${name}Logs`, {
            logGroupName: `/heckle/${name}`,
            retention: logs.RetentionDays.TWO_WEEKS,
            removalPolicy: RemovalPolicy.DESTROY,
          }),
        }),
      });
      const svc = new ecs.FargateService(this, `${name}Service`, {
        cluster,
        serviceName: `heckle-${name}`,
        taskDefinition: task,
        desiredCount: 1,
        assignPublicIp: true,
        vpcSubnets: { subnetType: ec2.SubnetType.PUBLIC },
        securityGroups: [tasksSg],
        circuitBreaker: { rollback: true },
        minHealthyPercent: name === "api" ? 100 : 0,
        maxHealthyPercent: 200,
        healthCheckGracePeriod: name === "api" ? Duration.seconds(180) : undefined,
        enableExecuteCommand: name === "api",
      });
      return { svc, container };
    };

    const api = service("api", "api", 512, 1024, { MIGRATE_ON_START: "true", FORWARDED_ALLOW_IPS: "*" });
    api.container.addPortMappings({ containerPort: API_PORT });
    listener.addTargets("ApiTargets", {
      priority: 1,
      conditions: [elbv2.ListenerCondition.httpHeader(ORIGIN_HEADER, [originSecret.secretValue.unsafeUnwrap()])],
      port: API_PORT,
      protocol: elbv2.ApplicationProtocol.HTTP,
      targets: [api.svc],
      deregistrationDelay: Duration.seconds(30),
      healthCheck: { path: "/health", healthyHttpCodes: "200", interval: Duration.seconds(20) },
    });
    service("dial", "worker-dial", 256, 512);
    service("analysis", "worker-analysis", 512, 1024);

    new CfnOutput(this, "ApiUrl", { value: `https://${apiHost}` });
    new CfnOutput(this, "GatewayWss", { value: `wss://${apiHost}` });
    new CfnOutput(this, "RecordingsBucket", { value: recordings.bucketName });
    new CfnOutput(this, "ClusterName", { value: cluster.clusterName });
    new CfnOutput(this, "DbSecretArn", { value: db.secret!.secretArn });
    new CfnOutput(this, "TwilioSecretName", { value: twilio.secretName });
  }
}
