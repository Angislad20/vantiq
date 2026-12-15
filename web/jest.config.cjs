/** @type {import('jest').Config} */
module.exports = {
  testEnvironment: "jsdom",
  roots: ["<rootDir>/src"],
  testMatch: ["**/*.test.ts", "**/*.test.tsx"],
  transform: {
    "^.+\\.(ts|tsx|js|jsx)$": ["babel-jest", { configFile: "./babel.config.cjs" }],
  },
  moduleNameMapper: {
    "\\.(css|less|scss)$": "<rootDir>/src/__mocks__/styleMock.cjs",
    "^solid-js/web$": "<rootDir>/node_modules/solid-js/web/dist/web.cjs",
    "^solid-js$": "<rootDir>/node_modules/solid-js/dist/solid.cjs",
  },
  transformIgnorePatterns: [
    "/node_modules/(?!(@solidjs/testing-library|solid-js)/)",
  ],
  setupFilesAfterEnv: ["<rootDir>/jest.setup.ts"],
};
