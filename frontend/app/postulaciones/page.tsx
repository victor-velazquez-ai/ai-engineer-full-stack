import { RecruiterPanel } from "@/components/recruiter-panel";

export default function ApplicationsPage() {
  const apiUrl = process.env.NEXT_PUBLIC_CRIBA_API_URL ?? "http://127.0.0.1:8000";
  return <RecruiterPanel apiUrl={apiUrl} />;
}
