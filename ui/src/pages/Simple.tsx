// Pages that are placeholders for now: step-9 pages, legal pages, not found.
import { Link } from "react-router-dom";
import { PageTitle } from "../components/ui";
import { brandName, useSession } from "../session";

export function ComingSoon({ title, what }: { title: string; what: string }) {
  return (
    <div>
      <PageTitle title={title} />
      <div className="rounded-xl border border-dashed border-line bg-surface p-8">
        <p className="text-lg">{what}</p>
        <p className="mt-2 text-ink-soft">This page is built in the next step. Until then, the briefing and search show the same items.</p>
        <Link to="/briefing" className="mt-4 inline-block font-semibold text-accent hover:underline">
          Back to your briefing
        </Link>
      </div>
    </div>
  );
}

const LEGAL: Record<string, { title: string; body: string[] }> = {
  privacy: {
    title: "Privacy notice",
    body: [
      "We keep your name, work email, organization, role and preferences so we can run your account and personalize your briefing.",
      "Every sign-in is recorded for security. If you agree to activity tracking, we also record which items you open, save and search for, to rank your briefing and improve the service. You can turn this off in Account at any time.",
      "IP addresses are stored only in a scrambled (hashed) form. Passwords are stored only as secure hashes.",
      "You can download everything we hold about you, or delete your account, from Account.",
      "Draft for the pilot: the final notice will be provided by the organization running the service.",
    ],
  },
  terms: {
    title: "Terms of use",
    body: [
      "The library summarizes public information from the sources shown on each item. Summaries may be written by AI; always check the original before acting.",
      "Nothing here is legal, financial or medical advice.",
      "Draft for the pilot: the final terms will be provided by the organization running the service.",
    ],
  },
  accessibility: {
    title: "Accessibility statement",
    body: [
      "We aim to meet WCAG 2.2 level AA: every page works with a keyboard, has visible focus, uses text of at least 16 pixels, and never relies on colour alone (impact levels also carry a word).",
      "If something is hard to use, please tell us through the support address at the bottom of each page.",
    ],
  },
  hipaa: {
    title: "HIPAA notice",
    body: [
      "This service is about running healthcare organizations. It is not designed to hold protected health information (PHI).",
      "Never enter patient names, record numbers, dates of service or any other patient details in searches, questions, notes or feedback.",
    ],
  },
};

export function Legal({ page }: { page: keyof typeof LEGAL }) {
  const { meta } = useSession();
  const p = LEGAL[page];
  return (
    <div className="max-w-3xl">
      <PageTitle title={p.title} subtitle={brandName(meta)} />
      <div className="space-y-4 text-lg leading-relaxed">
        {p.body.map((b) => (
          <p key={b}>{b}</p>
        ))}
      </div>
    </div>
  );
}

export function NotFound() {
  return (
    <div>
      <PageTitle title="Page not found" />
      <p>
        The page you asked for isn't here.{" "}
        <Link to="/" className="font-semibold text-accent hover:underline">
          Go to the start page
        </Link>
      </p>
    </div>
  );
}
