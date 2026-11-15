/** Match the server's owner-scoped idempotency identity without storing content. */
export async function agentRequestRunId(owner: string, conversationId: string, key: string): Promise<string> {
  const fields = [owner, `POST /agent-conversations/${conversationId}/messages`, key];
  const encoded = new TextEncoder().encode(`[${fields.map(value => JSON.stringify(value)).join(", ")}]`);
  const digest = await crypto.subtle.digest("SHA-256", encoded);
  return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
}
