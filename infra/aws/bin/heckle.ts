import { App } from "aws-cdk-lib";
import { HeckleStack, type HeckleConfig } from "../lib/heckle-stack";

const app = new App();

function required(name: string): string {
  const value = app.node.tryGetContext(name);
  if (typeof value !== "string" || !value.trim()) {
    throw new Error(`Missing CDK context "${name}". Pass -c ${name}=... (see infra/aws/README.md).`);
  }
  return value.trim();
}

const telephonyMode = app.node.tryGetContext("telephonyMode") ?? "simulated";
const billingDefaultPlan = app.node.tryGetContext("billingDefaultPlan") ?? "free";
if (!["simulated", "twilio"].includes(telephonyMode)) throw new Error("telephonyMode must be simulated or twilio");
const bedrockAuth = app.node.tryGetContext("bedrockAuth") ?? "iam";
if (!["iam", "apiKey"].includes(bedrockAuth)) throw new Error("bedrockAuth must be iam or apiKey");
if (!["free", "pro", "team"].includes(billingDefaultPlan)) throw new Error("billingDefaultPlan must be free, pro or team");

const config: HeckleConfig = {
  authIssuer: required("authIssuer").replace(/\/+$/, ""),
  webOrigin: required("webOrigin").replace(/\/+$/, ""),
  fastModel: required("fastModel"),
  smartModel: required("smartModel"),
  telephonyMode,
  billingDefaultPlan,
  bedrockAuth,
};

new HeckleStack(app, "Heckle", config, {
  env: { account: process.env.CDK_DEFAULT_ACCOUNT, region: "ap-southeast-2" },
  description: "Heckle API, workers, Postgres, Valkey, S3 and CloudFront",
});
