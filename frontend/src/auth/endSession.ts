/**
 * Ends the identity service's session with a hidden form POST (IA-15): the ID token travels in the body, so it never
 * appears in an address, the browser history or the gateway log.
 */
export function postToEndSession(endpoint: string, fields: Record<string, string>) {
  const form = document.createElement("form");
  form.method = "post";
  form.action = endpoint;
  form.hidden = true;
  for (const [name, value] of Object.entries(fields)) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = name;
    input.value = value;
    form.append(input);
  }
  document.body.append(form);
  form.submit();
}
