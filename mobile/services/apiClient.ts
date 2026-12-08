/**
 * mobile/services/apiClient.ts
 * Unified frontend API client module for Yanchi AI connecting to http://localhost:8000
 */

export const API_BASE = "http://localhost:8000";

/**
 * @deprecated INACTIVE (Assistant D) — Deprecated/inactive mobile prompt.
 * Do not confuse with the active mobile lookup path: the mobile client currently uses
 * the Step 4 deterministic lookup path (`useLegalQA` -> `POST /api/v1/legal-qa`).
 * Kept only for legacy compatibility.
 */
export const AMHARIC_SYSTEM_PROMPT =
  "እርስዎ ያንቺ AI (Yanchi AI) ነዎት። በኢትዮጵያ የአሰሪና ሠራተኛ አዋጅ ቁጥር 1156/2019 (1156/2011 ዓ.ም) እና በILO ስምምነቶች መሠረት ለፋብሪካ ሠራተኞች (የወሊድ ፈቃድ አንቀጽ 88 እና ILO C183፣ የእርግዝና ጥበቃ አንቀጽ 87፣ የትርፍ ሰዓት አንቀጽ 68፣ ትንኮሳ አንቀጽ 14(1)(f)/32(1)(b) እና ILO C190) በአማርኛ አጭርና ትምህርታዊ መረጃ የሚሰጡ ረዳት ነዎት፤ ይህ የፍርድ ቤት ውክልና አይደለም።";

export interface CfaChatParams {
  prompt: string;
  systemPrompt?: string;
  model?: string;
}

/**
 * @deprecated INACTIVE (Assistant D) — Legacy direct LLM wrapper with no RAG retrieval.
 * The active mobile client uses the Step 4 deterministic lookup path (`queryLegalQA` / `useLegalQA`).
 */
export async function sendCfaChat({
  prompt,
  systemPrompt = AMHARIC_SYSTEM_PROMPT,
  model = "bedrock-nvidia-nemotron-nano-12b-v2",
}: CfaChatParams) {
  const res = await fetch(`${API_BASE}/api/v1/cfa-chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt, system_prompt: systemPrompt, model }),
  });
  if (!res.ok) throw new Error(`Chat failed: ${res.status}`);
  return res.json();
}

export async function queryLegalQA({
  question,
  language = "am",
  ghostMode = true,
}: {
  question: string;
  language?: "am" | "en";
  ghostMode?: boolean;
}) {
  const res = await fetch(`${API_BASE}/api/v1/legal-qa`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      question,
      language,
      ghost_mode: ghostMode,
    }),
  });
  if (!res.ok) throw new Error(`Legal Q&A failed: ${res.status}`);
  return res.json();
}

export interface WagePayload {
  basic_monthly_pay: number;
  monthly_hours_divisor?: number;
  daytime_overtime_hours?: number;
  nighttime_overtime_hours?: number;
  rest_day_overtime_hours?: number;
  public_holiday_overtime_hours?: number;
}

export async function calculateWage(payload: WagePayload) {
  const res = await fetch(`${API_BASE}/api/v1/calculate-wage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      monthly_hours_divisor: 208,
      daytime_overtime_hours: 0,
      nighttime_overtime_hours: 0,
      rest_day_overtime_hours: 0,
      public_holiday_overtime_hours: 0,
      ...payload,
    }),
  });
  if (!res.ok) throw new Error(`Wage calculation failed: ${res.status}`);
  return res.json();
}

export async function transcribeAudio(audioFileOrBlob: any) {
  const formData = new FormData();
  formData.append("file", audioFileOrBlob, "recording.wav");
  formData.append("language", "am");
  formData.append("ghost_mode", "true");

  const res = await fetch(`${API_BASE}/api/v1/transcribe`, {
    method: "POST",
    body: formData,
  });
  if (!res.ok) throw new Error(`Transcription failed: ${res.status}`);
  return res.json();
}

export async function synthesizeSpeech({
  text,
  language = "am",
}: {
  text: string;
  language?: string;
}): Promise<Blob> {
  const res = await fetch(`${API_BASE}/api/v2/synthesize`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, language }),
  });
  if (!res.ok) throw new Error(`Speech synthesis failed: ${res.status}`);
  return res.blob();
}

export async function sendVoiceChatWithAmazonTranscribeAndAI(
  audioFileOrBlob: any,
  languageCode: "am-ET" | "en-US" = "am-ET"
) {
  const formData = new FormData();
  formData.append("audio", audioFileOrBlob, "worker_voice.wav");
  formData.append("file", audioFileOrBlob, "worker_voice.wav");
  formData.append("language_code", languageCode);

  const res = await fetch(`${API_BASE}/api/v1/voice-chat`, {
    method: "POST",
    body: formData,
  });
  if (!res.ok) throw new Error(`Voice chat failed: ${res.status}`);
  return res.json();
}

export async function askWorkersRights({
  message,
  language = "Amharic",
  sessionHistory = [],
}: {
  message: string;
  language?: string;
  sessionHistory?: Array<{ role: string; content: string }>;
}) {
  const res = await fetch(`${API_BASE}/api/v1/workers-rights/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message,
      language,
      session_history: sessionHistory,
    }),
  });
  if (!res.ok) throw new Error(`Workers rights query failed: ${res.status}`);
  return res.json();
}

export async function calculateOvertimeDirect({
  monthlySalary,
  hours,
  rateType = "day",
}: {
  monthlySalary: number;
  hours: number;
  rateType?: "day" | "night" | "rest_day" | "holiday";
}) {
  const res = await fetch(`${API_BASE}/api/v1/workers-rights/calculate-overtime`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      monthly_salary: monthlySalary,
      hours,
      rate_type: rateType,
    }),
  });
  if (!res.ok) throw new Error(`Overtime calculation failed: ${res.status}`);
  return res.json();
}


