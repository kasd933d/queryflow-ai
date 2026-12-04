import { useCallback, useEffect, useReducer, useRef } from 'react';
import { api } from '../api/client';

let counter = 0;
const nextId = () => `m${++counter}`;

const initialState = { messages: [], isSending: false, lastUserMessage: '' };

function reducer(state, action) {
  switch (action.type) {
    case 'send':
      return {
        ...state,
        isSending: true,
        lastUserMessage: action.text,
        messages: [
          ...state.messages,
          {
            id: action.userId,
            role: 'user',
            type: 'text',
            content: action.text,
            historyText: action.text,
          },
          { id: action.loadingId, role: 'assistant', type: 'loading', content: '' },
        ],
      };
    case 'resolve':
      return {
        ...state,
        isSending: false,
        messages: state.messages.flatMap((message) =>
          message.id === action.loadingId
            ? action.messages.map((item) => ({ ...item, elapsedMs: action.elapsedMs }))
            : [message],
        ),
      };
    case 'remove':
      return {
        ...state,
        messages: state.messages.filter((message) => message.id !== action.id),
      };
    case 'fail':
      return {
        ...state,
        isSending: false,
        messages: state.messages.map((message) =>
          message.id === action.loadingId
            ? {
                id: action.loadingId,
                role: 'assistant',
                type: 'error',
                content: action.message,
                errorCode: action.code,
                retryable: action.retryable,
              }
            : message,
        ),
      };
    case 'update':
      return {
        ...state,
        messages: state.messages.map((message) =>
          message.id === action.id ? { ...message, ...action.patch } : message,
        ),
      };
    default:
      return state;
  }
}

function buildAssistantMessages(response) {
  const intent = response.decision ? response.decision.intent : null;
  const base = {
    role: 'assistant',
    content: response.assistant_message || '',
    historyText: response.assistant_message || '',
    intent,
  };

  switch (response.status) {
    case 'CLARIFICATION_NEEDED':
      return [
        {
          ...base,
          type: 'clarification',
          clarificationQuestion: response.decision?.clarification_question || '',
          options: response.decision?.clarification_options || [],
          chosen: null,
        },
      ];
    case 'RESULT':
      return [{ ...base, type: 'result', result: response.result }];
    case 'INSERT_PREVIEW':
      return [{ ...base, type: 'preview', preview: response.preview }];
    case 'ERROR':
      return [{ ...base, type: 'error', errorCode: response.error?.code, retryable: true }];
    default:
      return [{ ...base, type: 'text' }];
  }
}

function buildHistory(messages) {
  return messages
    .filter((message) => message.historyText)
    .slice(-10)
    .map((message) => ({
      role: message.role,
      content: message.historyText,
      kind:
        message.type === 'clarification'
          ? 'clarification'
          : message.type === 'result'
            ? 'result'
            : message.type === 'preview'
              ? 'preview'
              : undefined,
    }));
}

/** Sends chat turns, keeps the transcript, and aborts in-flight requests on unmount. */
export function useChat({ provider, model, onActivity } = {}) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const stateRef = useRef(state);
  stateRef.current = state;
  const settingsRef = useRef({ provider, model });
  settingsRef.current = { provider, model };
  const activityRef = useRef(onActivity);
  activityRef.current = onActivity;
  const sendingRef = useRef(false);
  const abortRef = useRef(null);

  useEffect(
    () => () => {
      if (abortRef.current) abortRef.current.abort();
    },
    [],
  );

  const send = useCallback(async (raw) => {
    const text = String(raw || '').trim();
    if (!text || sendingRef.current) return;
    if (text.length > 2000) return;

    const history = buildHistory(stateRef.current.messages);
    const userId = nextId();
    const loadingId = nextId();
    dispatch({ type: 'send', text, userId, loadingId });
    sendingRef.current = true;

    const controller = new AbortController();
    abortRef.current = controller;
    const startedAt = performance.now();

    try {
      const response = await api.chat(
        {
          message: text,
          history,
          provider: settingsRef.current.provider,
          model: settingsRef.current.model,
        },
        { signal: controller.signal },
      );
      dispatch({
        type: 'resolve',
        loadingId,
        messages: buildAssistantMessages(response),
        elapsedMs: Math.round(performance.now() - startedAt),
      });
      if (activityRef.current) activityRef.current();
    } catch (error) {
      if (error.name === 'AbortError') {
        dispatch({ type: 'remove', id: loadingId });
        return;
      }
      dispatch({
        type: 'fail',
        loadingId,
        message: error.message,
        code: error.code,
        // Unreachable server (0) or a provider/DB outage (502/503) can be retried by
        // resending. A missing API key cannot: resending changes nothing.
        retryable: error.code !== 'PROVIDER_NOT_CONFIGURED' && (!error.status || error.status >= 500),
      });
    } finally {
      sendingRef.current = false;
      abortRef.current = null;
    }
  }, []);

  // Re-asking a failed chat turn sends no idempotency key: a chat turn never
  // wrote a row, and it returns a fresh preview (with its own key) if the intent
  // was an insert. Only the Preview Card's confirm carry an idempotency key.
  const retryLast = useCallback(() => {
    send(stateRef.current.lastUserMessage);
  }, [send]);

  const updateMessage = useCallback((id, patch) => {
    dispatch({ type: 'update', id, patch });
  }, []);

  const chooseOption = useCallback(
    (message, option) => {
      updateMessage(message.id, { chosen: option });
      send(option);
    },
    [send, updateMessage],
  );

  return { ...state, send, retryLast, chooseOption };
}
