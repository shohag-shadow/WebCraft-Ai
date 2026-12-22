import type { Metadata } from "next";
import { AuthForm } from "@/components/auth-form";
import { AuthLayout } from "@/components/auth-layout";

export const metadata: Metadata = {
  title: "Create account",
};

export default function SignupPage() {
  return (
    <AuthLayout
      title="Create your account"
      subtitle="Start building your brand strategy in a few minutes."
    >
      <AuthForm mode="signup" />
    </AuthLayout>
  );
}
