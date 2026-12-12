import { API_BASE_URL, apiClient, getAuthHeaders } from './api';

export const chatService = {
  /**
   * Stream chat workflow over SSE with proper multi-chunk buffering.
   */
  async streamChat(payload, onEvent, signal) {
    const response = await fetch(`${API_BASE_URL}/chat`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getAuthHeaders(),
      },
      body: JSON.stringify(payload),
      signal,
    });

    if (!response.ok) {
      let detail = `HTTP ${response.status}`;
      try {
        const errJson = await response.json();
        detail = errJson.detail || errJson.error || detail;
      } catch {
        // ignore JSON parse failure on error body
      }
      throw new Error(detail);
    }

    if (!response.body) {
      throw new Error('Streaming response body is unavailable.');
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';

    const dispatchBlock = (block) => {
      const lines = block.split(/\r?\n/);
      let eventName = 'message';
      const dataLines = [];
      for (const line of lines) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trimStart());
        }
      }
      if (!dataLines.length) return;
      const rawData = dataLines.join('\n');
      let parsed = {};
      try {
        parsed = JSON.parse(rawData);
      } catch (err) {
        console.error('Failed to parse SSE event payload', err);
      }
      onEvent(eventName, parsed);
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      let sepIdx = buffer.indexOf('\n\n');
      while (sepIdx !== -1) {
        const block = buffer.slice(0, sepIdx).trim();
        buffer = buffer.slice(sepIdx + 2);
        if (block) dispatchBlock(block);
        sepIdx = buffer.indexOf('\n\n');
      }
    }

    const tail = buffer.trim();
    if (tail) dispatchBlock(tail);
  },

  executeSql: (payload) => {
    return apiClient.post('/execute', payload);
  },

  validateSql: (payload) => {
    return apiClient.post('/validate', payload);
  },

  proposeWrite: (payload) => {
    return apiClient.post('/execute/propose', payload);
  },

  confirmWrite: (actionId, payload = {}) => {
    return apiClient.post(`/execute/confirm/${encodeURIComponent(actionId)}`, payload);
  },

  rejectWrite: (actionId) => {
    return apiClient.post(`/execute/reject/${encodeURIComponent(actionId)}`);
  },

  rollbackWrite: (actionId) => {
    return apiClient.post(`/execute/rollback/${encodeURIComponent(actionId)}`);
  },

  listPendingActions: () => {
    return apiClient.get('/execute/pending');
  },
};
