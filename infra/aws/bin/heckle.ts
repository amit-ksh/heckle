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
const llmProvider = app.node.tryGetContext("llmProvider") ?? "bedrock";
if (!["bedrock", "openai"].includes(llmProvider)) throw new Error("llmProvider must be bedrock or openai");
if (!["free", "pro", "team"].includes(billingDefaultPlan)) throw new Error("billingDefaultPlan must be free, pro or team");

const config: HeckleConfig = {
  authIssuer: required("authIssuer").replace(/\/+$/, ""),
  webOrigin: required("webOrigin").replace(/\/+$/, ""),
  fastModel: required("fastModel"),
  smartModel: required("smartModel"),
  telephonyMode,
  billingDefaultPlan,
  llmProvider,
  llmBaseUrl: llmProvider === "openai" ? required("llmBaseUrl") : "",
  llmFastOptions: app.node.tryGetContext("llmFastOptions") || "{}",
  llmSmartOptions: app.node.tryGetContext("llmSmartOptions") || "{}",
};

new HeckleStack(app, "Heckle", config, {
  env: { account: process.env.CDK_DEFAULT_ACCOUNT, region: "ap-southeast-2" },
  description: "Heckle API, workers, Postgres, Valkey, S3 and CloudFront",
});
