import { type FormEvent, useState } from "react";
import { api, message } from "../api";
import { Button, Panel, Problem, inputLook } from "./ui";

export function Login({ onDone }: { onDone: () => void }) {
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      await api.login(token);
      onDone();
    } catch (e) {
      setError(message(e));
    }
  }
  return (
    <main className="mx-auto mt-24 max-w-sm px-4">
      <Panel title="Open Oculyx">
        <form onSubmit={submit}>
          <label htmlFor="token" className="mb-1 block text-sm">
            Access token from your settings file
          </label>
          <input
            id="token"
            type="password"
            autoComplete="current-password"
            className={inputLook}
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
          <Button primary type="submit" className="mt-3" disabled={!token}>
            Open
          </Button>
          <Problem text={error} />
        </form>
      </Panel>
    </main>
  );
}
