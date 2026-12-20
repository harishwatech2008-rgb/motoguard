import '@testing-library/jest-dom/vitest';

// Provide ResizeObserver stub for Recharts ResponsiveContainer in jsdom
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

globalThis.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver;
