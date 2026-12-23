export type User = {
  id: number;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
};

export type TokenPair = {
  access_token: string;
  refresh_token: string;
  token_type: string;
};

export type ApprovalQuestionType =
  | "ask_user_question"
  | "give_option_one"
  | "give_option_multi_select";

export type ApprovalOption = {
  id: string;
  label: string;
  description?: string | null;
  custom?: string | null;
};

export type ApprovalQuestion = {
  id: string;
  type: ApprovalQuestionType;
  question: string;
  description?: string | null;
  options: ApprovalOption[];
  allow_custom?: boolean;
};

export type ColorSwatch = {
  name?: string;
  hex_code?: string;
};

export type BrandGuideline = {
  brand_positioning?: string;
  brand_personality_and_tone_of_voice?: string[];
  brand_messaging?: {
    tagline?: string;
    key_messaging_points?: string[];
  };
  color_palette?: {
    primary?: ColorSwatch;
    secondary?: ColorSwatch;
    accent?: ColorSwatch;
    background?: ColorSwatch;
  };
  typography?: {
    heading_font?: string;
    body_font?: string;
  };
  visual_style_guidelines?: string[];
};

export type PollStepStatus = "pending" | "running" | "completed" | "failed";

export type PollStep = {
  id: string;
  label: string;
  phase: string;
  status: PollStepStatus;
  message?: string | null;
  attempts: number;
};

export type TaskBusiness = {
  business_name: string;
  business_type: string;
  description: string;
};

export type GeneratedWebsite = {
  html?: string;
  pages?: string[];
  page_list?: { slug: string; page_name: string; file_name: string }[];
};

export type ChatMessage = {
  role: "user" | "assistant";
  content: string;
  created_at?: number | null;
  action?: "pick_element" | null;
  manager_response?: {
    intent: "answer" | "website_updated" | "pick_element" | "edit_failed";
    message: string;
  } | null;
  selected_element_id?: string | null;
  selected_page_slug?: string | null;
};

export type TaskPoll = {
  task_id: string;
  job_id?: string | null;
  state: string;
  phase: string;
  phase_label: string;
  progress: number;
  message: string;
  steps: PollStep[];
  latest_event?: Record<string, unknown> | null;
  history: Record<string, unknown>[];
  chat_messages: ChatMessage[];
  brand_guideline?: BrandGuideline | null;
  approval_questions: ApprovalQuestion[];
  result?: Record<string, unknown> | null;
  error?: string | null;
  retry_count: number;
  max_retries: number;
  business: TaskBusiness;
  created_at?: string | null;
};

export type TaskDispatched = {
  task_id: string;
  job_id: string;
  status: string;
};

export type QuestionAnswer = {
  question_id: string;
  question?: string;
  question_type?: string;
  selected_option_ids: string[];
  selected_labels: string[];
  custom?: string;
  option_custom: Record<string, string>;
};

export type TaskListItem = {
  task_id: string;
  business_name: string;
  business_type: string;
  description: string;
  created_at?: string | null;
  brand_guideline_approved: boolean;
  has_website: boolean;
  state: string;
};
