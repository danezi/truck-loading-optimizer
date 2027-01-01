/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL of the API; `/api` when unset. */
  readonly VITE_API_URL?: string;
  /** `pilot` offers the lashing mode in a production build (ADR-0079 section 4). */
  readonly VITE_LASHING_MODE?: string;
}
