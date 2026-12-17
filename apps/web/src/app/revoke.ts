/** Ending a session on the server (SE-02). */
import type { ApiClient } from "../api/client";

/**
 * Tell the server that a token is no longer used; a second try follows when no answer comes.
 *
 * Nobody waits for it: this device has forgotten the token either way, and without any answer the
 * server ends the session by itself after eight hours at the latest (ADR-0038).
 *
 * @param api - The API client.
 * @param token - The token.
 * @returns Whether the server has ended the session.
 */
export async function revoke(api: ApiClient, token: string): Promise<boolean> {
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const { response } = await api.POST("/v1/auth/logout", { headers });
      if (response.ok || response.status === 401) {
        return true; // ended now, or before
      }
    } catch (error) {
      // No connection (TypeError) or no answer in time (DOMException): worth the second try.
      if (!(error instanceof TypeError || error instanceof DOMException)) {
        throw error;
      }
    }
  }
  return false;
}
