export type Profile = {
  full_name: string;
  email: string;
  phone: string;
  location: string;
  current_title: string;
  years_experience: number;
  skills: string[];
};

export type Evidence = { fragment: string; filename: string; label: "CV sintético" };

export type Application = {
  id: string;
  stage: "new";
  vacancy: { id: string; title: string };
  candidate: { id: string; full_name: string };
  cv: { id: string; filename: string; sha256: string; status: "new" | "extracted" };
  extraction: {
    id: string;
    provider: "fake" | "openai";
    model: string;
    profile: Profile;
    original_profile: Profile;
    evidence: Record<keyof Profile, Evidence>;
  };
  feedback: null | {
    verdict: "accepted" | "corrected" | "rejected";
    reviewer_username: string;
    corrected_profile: Profile | null;
    reviewed_at: string;
  };
};

export type Phase =
  | "idle"
  | "uploading"
  | "extracting"
  | "ready"
  | "streaming"
  | "stopped"
  | "complete"
  | "error";

export type Credentials = { username: string; password: string };
