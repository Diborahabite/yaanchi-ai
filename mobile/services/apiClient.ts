/**
 * mobile/services/apiClient.ts
 * Unified frontend API client module reading EXPO_PUBLIC_API_URL and EXPO_PUBLIC_APP_KEY.
 */

import { API_ORIGIN, getApiHeaders } from '../constants/Api';

export const API_BASE = API_ORIGIN;

// TODO: Requires lawyer sign-off
/**
 * @deprecated INACTIVE (Assistant D) — Deprecated legacy prompt kept only for reference.
 * Active chat and lookup flows rely on server-side grounded prompts only.
 */
export const AMHARIC_SYSTEM_PROMPT =
  "እርስዎ ያንቺ AI (Yanchi AI) ነዎት። በኢትዮጵያ የአሰሪና ሠራተኛ አዋጅ ቁጥር 1156/2019 (1156/2011 ዓ.ም) እና በILO ስምምነቶች መሠረት ለፋብሪካ ሠራተኞች (የወሊድ ፈቃድ አንቀጽ 88 እና ILO C183፣ የእርግዝና ጥበቃ አንቀጽ 87፣ የትርፍ ሰዓት አንቀጽ 67(2) እና 68፣ በአሰሪ የሚፈጸም ትንኮሳ አንቀጽ 14(1)(h) እና በአሰሪ/ኃላፊ ትንኮሳ ምክንያት ውል ማቋረጥ አንቀጽ 32(1)(b)/41(2) እና ILO C190) በአማርኛ አጭርና ትምህርታዊ መረጃ የሚሰጡ ረዳት ነዎት፤ ይህ የፍርድ ቤት ውክልና አይደለም።";

export async function queryLegalQA({
  question,
  language = "am",
  ghostMode = true,
}: {
  question: string;
  language?: "am" | "en" | "om" | "ti";
  ghostMode?: boolean;
}) {
  const res = await fetch(`${API_BASE}/api/v1/legal-qa`, {
    method: "POST",
    headers: getApiHeaders(true),
    body: JSON.stringify({
      question: question.slice(0, 1000),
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
    headers: getApiHeaders(false),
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
    headers: getApiHeaders(true),
    body: JSON.stringify({ text: text.slice(0, 1000), language }),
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
    headers: getApiHeaders(false),
    body: formData,
  });
  if (!res.ok) throw new Error(`Voice chat failed: ${res.status}`);
  return res.json();
}

export async function askWorkersRights({
  message,
  language = "am",
  sessionHistory = [],
}: {
  message: string;
  language?: "am" | "en" | "om" | "ti";
  sessionHistory?: Array<{ role: "user"; content: string }>;
}) {
  const res = await fetch(`${API_BASE}/api/v1/chat`, {
    method: "POST",
    headers: getApiHeaders(true),
    body: JSON.stringify({
      query: message.slice(0, 1000),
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
  monthlyHoursDivisor = 208,
}: {
  monthlySalary: number;
  hours: number;
  rateType?: "day" | "night" | "rest_day" | "holiday";
  monthlyHoursDivisor?: number;
}) {
  const res = await fetch(`${API_BASE}/api/v1/workers-rights/calculate-overtime`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      monthly_salary: monthlySalary,
      hours,
      rate_type: rateType,
      monthly_hours_divisor: monthlyHoursDivisor,
    }),
  });
  if (!res.ok) throw new Error(`Overtime calculation failed: ${res.status}`);
  return res.json();
}
