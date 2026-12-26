import { type FormEvent, useState } from "react";
import { api, message } from "../api";
import { Button, Eye, Problem, input } from "./ui";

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
    <main className="mx-auto max-w-sm px-4 pt-[18vh]">
      <Eye look="off" className="size-14" />
      <h1 className="mt-5 text-4xl font-bold tracking-tight">Open Oculyx</h1>
      <form onSubmit={(e) => void submit(e)} className="mt-6">
        <label htmlFor="token" className="mb-2 block font-semibold">
          Access token
        </label>
        <input
          id="token"
          type="password"
          autoComplete="current-password"
          aria-describedby="token-hint"
          className={input}
          value={token}
          onChange={(e) => setToken(e.target.value)}
        />
        <p id="token-hint" className="mt-2 text-soft">
          It is in the settings file of the computer that runs Oculyx.
        </p>
        <Button look="primary" type="submit" className="mt-5 w-full" disabled={!token}>
          Open
        </Button>
        <Problem text={error} />
      </form>
    </main>
  );
}
