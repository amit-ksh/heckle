import { clerkSetup } from "@clerk/testing/playwright";

/** Fetches a Clerk testing token (needs CLERK_SECRET_KEY and the publishable key in the environment). */
export default async function globalSetup() {
  await clerkSetup();
}
