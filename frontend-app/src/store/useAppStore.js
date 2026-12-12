import { create } from 'zustand';

const DEFAULT_SETTINGS = {
  dialect: 'postgresql',
  strictMode: true,
  autoVisualize: true,
};

function loadJson(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

function loadString(key, fallback) {
  try {
    return localStorage.getItem(key) || fallback;
  } catch {
    return fallback;
  }
}

export const useAppStore = create((set) => ({
  activeConnection: loadString('copilot_active_connection', 'default'),
  setActiveConnection: (conn) => {
    try {
      localStorage.setItem('copilot_active_connection', conn || 'default');
    } catch {
      // ignore storage errors
    }
    set({ activeConnection: conn || 'default' });
  },
  isSidebarOpen: true,
  toggleSidebar: () => set((state) => ({ isSidebarOpen: !state.isSidebarOpen })),

  settings: { ...DEFAULT_SETTINGS, ...loadJson('copilot_settings', {}) },
  updateSettings: (nextSettings) => {
    set((state) => {
      const merged = { ...state.settings, ...nextSettings };
      try {
        localStorage.setItem('copilot_settings', JSON.stringify(merged));
      } catch {
        // ignore storage errors
      }
      return { settings: merged };
    });
  },

  authToken: loadString('copilot_auth_token', ''),
  currentUser: loadJson('copilot_user', null),
  workspaces: loadJson('copilot_workspaces', []),
  isAuthModalOpen: false,
  setAuthModalOpen: (open) => set({ isAuthModalOpen: open }),
  setAuthToken: (token) => {
    try {
      if (token) {
        localStorage.setItem('copilot_auth_token', token);
      } else {
        localStorage.removeItem('copilot_auth_token');
      }
    } catch {
      // ignore storage errors
    }
    set({ authToken: token || '' });
  },
  setWorkspaces: (workspaces) => {
    try {
      localStorage.setItem('copilot_workspaces', JSON.stringify(workspaces || []));
    } catch {
      // ignore storage errors
    }
    set({ workspaces: workspaces || [] });
  },
  setAuthSession: (token, user, workspaces) => {
    try {
      if (token) {
        localStorage.setItem('copilot_auth_token', token);
      } else {
        localStorage.removeItem('copilot_auth_token');
      }
      if (user) {
        localStorage.setItem('copilot_user', JSON.stringify(user));
      } else {
        localStorage.removeItem('copilot_user');
      }
      if (workspaces !== undefined) {
        localStorage.setItem('copilot_workspaces', JSON.stringify(workspaces || []));
      }
    } catch {
      // ignore storage errors
    }
    set((state) => ({
      authToken: token || '',
      currentUser: user || null,
      workspaces: workspaces !== undefined ? workspaces || [] : state.workspaces,
    }));
  },
  logout: () => {
    try {
      localStorage.removeItem('copilot_auth_token');
      localStorage.removeItem('copilot_user');
      localStorage.removeItem('copilot_workspaces');
      localStorage.removeItem('copilot_active_connection');
    } catch {
      // ignore storage errors
    }
    set({
      authToken: '',
      currentUser: null,
      workspaces: [],
      activeConnection: 'default',
      messages: [],
      conversationId: null,
      currentSQL: null,
      queryResult: null,
      visualization: null,
      insights: null,
      pendingAction: null,
      workflowState: null,
    });
  },

  theme: 'dark',
  setTheme: (theme) => set({ theme }),
  animationPreferences: true,
  setAnimationPreferences: (pref) => set({ animationPreferences: pref }),

  conversationId: null,
  setConversationId: (id) => set({ conversationId: id }),
  messages: [],
  addMessage: (message) => set((state) => ({ messages: [...state.messages, message] })),
  setMessages: (messages) => set({ messages }),
  loadSession: ({ conversationId, messages, currentSQL }) =>
    set({
      conversationId,
      messages: messages || [],
      currentSQL: currentSQL || null,
      queryResult: null,
      visualization: null,
      insights: null,
      pendingAction: null,
      workflowState: null,
    }),
  clearConversation: () =>
    set({
      messages: [],
      conversationId: null,
      currentSQL: null,
      queryResult: null,
      visualization: null,
      insights: null,
      pendingAction: null,
      workflowState: null,
    }),

  currentSQL: null,
  setCurrentSQL: (sql) => set({ currentSQL: sql }),
  pendingAction: null,
  setPendingAction: (pendingAction) => set({ pendingAction }),
  queryResult: null,
  setQueryResult: (result) => set({ queryResult: result }),
  visualization: null,
  setVisualization: (data) => set({ visualization: data }),
  insights: null,
  setInsights: (insights) => set({ insights }),
  workflowState: null,
  setWorkflowState: (workflowState) => set({ workflowState }),

  selectedDatabase: null,
  setSelectedDatabase: (db) => set({ selectedDatabase: db }),
  selectedSchema: null,
  setSelectedSchema: (schema) => set({ selectedSchema: schema }),
  loading: false,
  setLoading: (loading) => set({ loading }),
  errors: null,
  setErrors: (errors) => set({ errors }),
}));
