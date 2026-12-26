const link = "font-semibold underline underline-offset-4";

/** Only in the online demo: says what it is before anything else can be believed. */
export function DemoNotice() {
  return (
    <p className="border-b border-line bg-raised">
      <span className="mx-auto block max-w-7xl px-4 py-3 sm:px-6">
        <strong>This is a demo.</strong> You are seeing a real run of Oculyx, recorded and played back as if it were now.
        The falls are acted clips from{" "}
        <a className={link} href="https://doi.org/10.5281/zenodo.12921216">
          GMDCSA24
        </a>{" "}
        (CC BY 4.0), and the people were blurred.{" "}
        <a className={link} href="https://github.com/satyamshrivastav955-dotcom/oculyx">
          Use it with your own camera
        </a>
      </span>
    </p>
  );
}
