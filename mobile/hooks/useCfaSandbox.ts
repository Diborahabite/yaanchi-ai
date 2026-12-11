/**
 * mobile/hooks/useCfaSandbox.ts
 * @deprecated INACTIVE (Assistant D) — Direct /cfa-chat sandbox endpoint is locked behind
 * server-side admin authentication. Mobile clients use useLegalQA -> /api/v1/legal-qa.
 */

import { useState } from 'react';
import { useLegalQA } from './useLegalQA';

export interface CfaChatResponse {
  success: boolean;
  content?: string;
  data?: any;
  error?: string;
}

export function useCfaSandbox() {
  const { ask, loading, error } = useLegalQA();
  const [response, setResponse] = useState<CfaChatResponse | null>(null);

  const querySandbox = async (prompt: string): Promise<CfaChatResponse> => {
    await ask(prompt, 'am', true);
    const res: CfaChatResponse = { success: !error };
    setResponse(res);
    return res;
  };

  return {
    querySandbox,
    loading,
    error,
    response,
  };
}
