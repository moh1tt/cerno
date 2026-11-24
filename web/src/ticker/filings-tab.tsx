// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Filings tab (EQ-80..82): SEC filings with type filters, an inline reader split into Items
 * (Risk Factors, MD&A…) and, for a 10-K, the risk-factor changes against the prior 10-K.
 * Documents need `filings.document` (SEC EDGAR); the list works on demo data.
 */
import { useNavigate } from "@tanstack/react-router";
import { ArrowLeft, ExternalLink, FileText } from "lucide-react";
import { useMemo, useState } from "react";

import {
  CapabilityGate,
  EmptyState,
  ErrorState,
  FreshnessBadge,
  Skeleton,
  Tooltip,
  cn,
} from "@cerno/ui";

import {
  type DiffSentence,
  type FilingDocument,
  type FilingItem,
  useFilingDocument,
  useFilings,
  useRiskDiff,
} from "../lib/api/use-filings";
import { useProviders } from "../lib/api/use-providers";
import { Toggle } from "./controls";
import { FILING_GROUPS, type FilingsView, describeFiling } from "./filings-view";

const PAGE = 150;
const MDA = new Set(["7", "I-2"]);
const ET = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "America/New_York",
});
const PERIOD = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

const filedOn = (f: FilingItem) => ET.format(new Date(f.filed_at));
const periodOf = (f: FilingItem) =>
  f.period_of_report ? PERIOD.format(new Date(`${f.period_of_report}T00:00:00Z`)) : null;

function useSecSetup() {
  const navigate = useNavigate();
  return (provider?: string) =>
    void navigate({ to: "/setup", search: { step: "keys", provider: provider ?? "sec_edgar" } });
}

export function FilingsTab({
  symbol,
  isFund,
  view,
  onView,
}: {
  symbol: string;
  isFund: boolean;
  view: FilingsView;
  onView: (patch: Partial<FilingsView>) => void;
}) {
  const query = useFilings(symbol);
  const providers = useProviders();
  const onAddKey = useSecSetup();
  const [limit, setLimit] = useState(PAGE);
  const filings = useMemo(() => query.data?.data.filings ?? [], [query.data]);
  const meta = query.data?.meta;
  const missing = meta?.missing_capabilities ?? [];
  const counts = useMemo(() => {
    const c = new Map<string, number>([["all", filings.length]]);
    for (const f of filings) c.set(f.group, (c.get(f.group) ?? 0) + 1);
    return c;
  }, [filings]);
  const shown = view.group === "all" ? filings : filings.filter((f) => f.group === view.group);
  const selected = filings.find((f) => f.accession === view.acc);
  const providerId = meta?.provider ?? undefined;
  const providerName = providerId
    ? (providers.data?.find((p) => p.id === providerId)?.display_name ?? providerId)
    : undefined;

  if (query.isPending)
    return (
      <div className="flex flex-col gap-1.5" aria-busy="true" aria-label="Loading filings">
        <Skeleton className="h-8 w-full max-w-xl" />
        {Array.from({ length: 10 }, (_, i) => (
          <Skeleton key={i} className="h-row w-full max-w-sm" />
        ))}
      </div>
    );
  if (query.isError)
    return (
      <ErrorState
        title="Filings didn't load"
        detail="The request failed. Settings → Data health shows provider status."
        onRetry={() => void query.refetch()}
      />
    );
  if (filings.length === 0)
    return missing.includes("filings.list") ? (
      <CapabilityGate
        missing
        capability="filings.list"
        reason="Filings come from SEC EDGAR, which is free and needs only a contact email."
        unlockedBy={[{ id: "sec_edgar", name: "SEC EDGAR", note: "free, email only" }]}
        onAddKey={onAddKey}
      />
    ) : (
      <EmptyState
        title={isFund ? "No company filings for this fund" : "No filings found"}
        description={
          isFund
            ? "ETFs file fund reports, not 10-Ks or 10-Qs."
            : "SEC EDGAR has no filings for this symbol yet."
        }
      />
    );

  return (
    <div className="flex flex-col gap-3">
      <div
        role="radiogroup"
        aria-label="Filing type"
        className={cn("flex flex-wrap gap-1.5", selected && "max-lg:hidden")}
      >
        {FILING_GROUPS.filter((g) => g.id === "all" || counts.get(g.id)).map((g) => (
          <button
            key={g.id}
            type="button"
            role="radio"
            aria-checked={view.group === g.id}
            onClick={() => {
              setLimit(PAGE);
              onView({ group: g.id });
            }}
            className={cn(
              "inline-flex h-7 items-center gap-1.5 rounded-button border border-subtle px-2.5 text-dense text-secondary hover:text-primary",
              view.group === g.id && "border-strong bg-hover font-medium text-primary",
            )}
          >
            {g.label}
            <span className="text-micro text-tertiary tnum">{counts.get(g.id) ?? 0}</span>
          </button>
        ))}
      </div>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]">
        <section
          aria-label={`${symbol} SEC filings`}
          className={cn(
            "min-w-0 rounded-card border border-subtle bg-surface lg:sticky lg:top-4 lg:max-h-[calc(100dvh-14rem)] lg:overflow-y-auto",
            selected && "max-lg:hidden",
          )}
        >
          {shown.length === 0 ? (
            <p className="px-4 py-6 text-dense text-tertiary">No filings of this type.</p>
          ) : (
            <ul className="divide-y divide-subtle">
              {shown.slice(0, limit).map((f) => (
                <li key={f.accession}>
                  <button
                    type="button"
                    aria-current={f.accession === view.acc ? "true" : undefined}
                    onClick={() => onView({ acc: f.accession, sec: undefined, diff: false })}
                    className={cn(
                      "flex w-full items-start gap-3 px-3 py-2 text-left hover:bg-hover focus-visible:bg-hover focus-visible:outline-none",
                      f.accession === view.acc && "bg-hover",
                    )}
                  >
                    <span className="w-20 shrink-0 rounded-chip border border-subtle px-1.5 text-center font-mono text-micro leading-5 text-primary">
                      {f.form}
                    </span>
                    <span className="flex min-w-0 flex-col">
                      <span className="text-dense text-primary tnum">{filedOn(f)}</span>
                      <span className="truncate text-micro text-tertiary">
                        {[
                          describeFiling(f.form, f.description),
                          periodOf(f) && `period ${periodOf(f)}`,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {shown.length > limit && (
            <button
              type="button"
              onClick={() => setLimit((n) => n + PAGE)}
              className="w-full border-t border-subtle px-3 py-2 text-dense text-secondary hover:bg-hover hover:text-primary"
            >
              Show more ({shown.length - limit} left)
            </button>
          )}
        </section>

        <div className={cn("min-w-0", !selected && "max-lg:hidden")}>
          {selected ? (
            <Reader
              key={selected.accession}
              symbol={symbol}
              filing={selected}
              view={view}
              onView={onView}
            />
          ) : (
            <EmptyState
              icon={FileText}
              title="Pick a filing to read it here"
              description="10-Ks and 10-Qs open at their sections; a 10-K can show what changed in its risk factors since the year before."
            />
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-micro text-tertiary">
        {meta?.fetched_at && (
          <FreshnessBadge
            freshness={
              providerId === "demo"
                ? { kind: "demo" }
                : { kind: "asof", at: new Date(meta.fetched_at) }
            }
            {...(providerId
              ? { provider: { id: providerId, name: providerName ?? providerId } }
              : {})}
          />
        )}
        <span>Dates are when the SEC accepted the filing (ET).</span>
      </div>
    </div>
  );
}

function defaultSection(doc: FilingDocument, wanted: string | undefined): string | undefined {
  const ids = doc.sections.map((s) => s.id);
  if (wanted && ids.includes(wanted)) return wanted;
  return doc.risk_section ?? ids.find((id) => id !== "cover") ?? ids[0];
}

function Reader({
  symbol,
  filing,
  view,
  onView,
}: {
  symbol: string;
  filing: FilingItem;
  view: FilingsView;
  onView: (patch: Partial<FilingsView>) => void;
}) {
  const query = useFilingDocument(symbol, filing.accession);
  const onAddKey = useSecSetup();
  const doc = query.data?.data ?? null;
  const sectionId = doc ? defaultSection(doc, view.sec) : undefined;
  const section = doc?.sections.find((s) => s.id === sectionId);
  const canDiff = !!doc?.diff_against && sectionId === doc.risk_section;
  const showDiff = canDiff && view.diff;
  const quick = doc?.sections.filter((s) => s.id === doc.risk_section || MDA.has(s.id)) ?? [];
  const period = periodOf(filing);

  return (
    <article
      aria-label={`${filing.form} filed ${filedOn(filing)}`}
      className="flex min-w-0 flex-col gap-3 rounded-card border border-subtle bg-surface p-4"
    >
      <header className="flex flex-wrap items-start gap-x-3 gap-y-2">
        <button
          type="button"
          onClick={() => onView({ acc: undefined, sec: undefined, diff: false })}
          className="inline-flex h-7 items-center gap-1 rounded-button px-1.5 text-dense text-secondary hover:bg-hover hover:text-primary lg:hidden"
        >
          <ArrowLeft aria-hidden className="size-3.5" />
          All filings
        </button>
        <div className="flex min-w-0 flex-col">
          <h2 className="text-section font-semibold text-primary">
            {filing.form}
            <span className="ml-2 text-dense font-normal text-secondary tnum">
              filed {filedOn(filing)}
              {period && ` · period ${period}`}
            </span>
          </h2>
          {describeFiling(filing.form, filing.description) && (
            <p className="text-dense text-tertiary">
              {describeFiling(filing.form, filing.description)}
            </p>
          )}
        </div>
        <a
          href={filing.url}
          target="_blank"
          rel="noreferrer noopener"
          className="ml-auto inline-flex h-7 items-center gap-1 rounded-button px-2 text-dense text-secondary hover:bg-hover hover:text-primary"
        >
          Open on sec.gov
          <ExternalLink aria-hidden className="size-3.5" />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
      </header>

      {query.isPending ? (
        <div className="flex flex-col gap-2" aria-busy="true" aria-label="Loading the filing">
          <Skeleton className="h-8 w-64" />
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className="h-4 w-full" />
          ))}
        </div>
      ) : query.isError ? (
        <ErrorState
          title="This filing didn't load"
          detail="SEC EDGAR didn't answer, or the document is unavailable. You can still open it on sec.gov."
          onRetry={() => void query.refetch()}
        />
      ) : !doc ? (
        <CapabilityGate
          missing
          capability="filings.document"
          reason="Reading filings here needs SEC EDGAR, which is free and needs only a contact email. Demo data has the list but not the documents."
          unlockedBy={[{ id: "sec_edgar", name: "SEC EDGAR", note: "free, email only" }]}
          onAddKey={onAddKey}
        />
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            {doc.sections.length > 1 && (
              <label className="flex min-w-0 items-center gap-2 text-dense text-secondary">
                Section
                <select
                  value={sectionId}
                  onChange={(e) => onView({ sec: e.target.value, diff: false })}
                  className="h-7 min-w-0 max-w-[min(28rem,100%)] rounded-button border border-subtle bg-surface px-2 text-dense text-primary"
                >
                  {doc.sections.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {quick
              .filter((s) => s.id !== sectionId)
              .map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => onView({ sec: s.id, diff: false })}
                  className="h-7 rounded-button px-2 text-dense text-secondary hover:bg-hover hover:text-primary"
                >
                  {s.id === doc.risk_section ? "Risk factors" : "MD&A"}
                </button>
              ))}
            {canDiff && doc.diff_against && (
              <Toggle
                pressed={view.diff}
                onChange={(on) => onView({ sec: sectionId, diff: on })}
                hint={`Sentences added, edited or removed since the 10-K filed ${filedOn(doc.diff_against)}.`}
              >
                Changes vs prior 10-K
              </Toggle>
            )}
          </div>
          {showDiff ? (
            <RiskDiffView symbol={symbol} accession={filing.accession} />
          ) : section ? (
            <SectionText text={section.text} />
          ) : null}
        </>
      )}
    </article>
  );
}

const isHeading = (line: string) => line.length < 100 && !/[.:;,]$/.test(line);

function SectionText({ text }: { text: string }) {
  const lines = useMemo(() => text.split("\n").filter((l) => l.trim()), [text]);
  return (
    <div className="flex max-w-[80ch] flex-col gap-2 text-body leading-relaxed text-secondary">
      {lines.map((line, i) =>
        isHeading(line) ? (
          <p
            key={i}
            className="pt-2 font-medium text-primary [contain-intrinsic-size:auto_1.5rem] [content-visibility:auto]"
          >
            {line}
          </p>
        ) : (
          <p key={i} className="[contain-intrinsic-size:auto_4rem] [content-visibility:auto]">
            {line}
          </p>
        ),
      )}
    </div>
  );
}

function Mark({ s }: { s: DiffSentence }) {
  if (s.status === "added")
    return (
      <ins className="rounded-chip bg-tint-up px-0.5 text-primary no-underline">
        <span aria-hidden className="mr-0.5 font-semibold text-up">
          +
        </span>
        <span className="sr-only">Added: </span>
        {s.text}
      </ins>
    );
  if (s.status === "edited")
    return (
      <Tooltip content={<span className="block max-w-sm">Was: {s.prior}</span>}>
        <ins
          tabIndex={0}
          className="rounded-chip bg-accent-tint px-0.5 text-primary no-underline outline-none focus-visible:ring-2 focus-visible:ring-accent/50"
        >
          <span aria-hidden className="mr-0.5 font-semibold text-accent">
            ~
          </span>
          <span className="sr-only">Edited (previously: {s.prior}). Now: </span>
          {s.text}
        </ins>
      </Tooltip>
    );
  return <span>{s.text}</span>;
}

function RiskDiffView({ symbol, accession }: { symbol: string; accession: string }) {
  const query = useRiskDiff(symbol, accession, true);
  const [changesOnly, setChangesOnly] = useState(true);
  const diff = query.data;
  const blocks = useMemo(() => {
    if (!diff) return [];
    const out: ({ kind: "p"; sentences: DiffSentence[] } | { kind: "gap"; count: number })[] = [];
    for (const p of diff.paragraphs) {
      const changed = p.some((s) => s.status !== "same");
      if (!changesOnly || changed) out.push({ kind: "p", sentences: p });
      else {
        const last = out[out.length - 1];
        if (last?.kind === "gap") last.count += 1;
        else out.push({ kind: "gap", count: 1 });
      }
    }
    return out;
  }, [diff, changesOnly]);

  if (query.isPending)
    return (
      <div className="flex flex-col gap-2" aria-busy="true" aria-label="Comparing risk factors">
        <Skeleton className="h-5 w-96 max-w-full" />
        {Array.from({ length: 6 }, (_, i) => (
          <Skeleton key={i} className="h-4 w-full" />
        ))}
      </div>
    );
  if (query.isError || !diff)
    return (
      <ErrorState
        title="The comparison didn't load"
        detail="Item 1A must be found in both 10-Ks. Some companies put risk factors in an exhibit instead."
        onRetry={() => void query.refetch()}
      />
    );
  const none = diff.added + diff.edited + diff.removed_count === 0;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <p role="status" className="text-dense text-secondary">
          Since the 10-K filed {filedOn(diff.prior)}:{" "}
          <span className="font-medium text-primary tnum">+{diff.added}</span> added,{" "}
          <span className="font-medium text-primary tnum">~{diff.edited}</span> edited,{" "}
          <span className="font-medium text-primary tnum">−{diff.removed_count}</span> removed
          sentences; <span className="tnum">{diff.unchanged}</span> unchanged.
        </p>
        <Toggle
          pressed={changesOnly}
          onChange={setChangesOnly}
          hint="Collapse paragraphs where nothing changed."
        >
          Changes only
        </Toggle>
      </div>
      <p className="flex flex-wrap gap-x-3 gap-y-1 text-micro text-tertiary">
        <span>
          <span className="rounded-chip bg-tint-up px-1 text-up">+</span> added
        </span>
        <span>
          <span className="rounded-chip bg-accent-tint px-1 text-accent">~</span> edited (hover or
          focus for the old wording)
        </span>
        <span>
          <span className="rounded-chip bg-tint-down px-1 text-down">−</span> removed (listed below)
        </span>
      </p>
      {none ? (
        <p className="text-dense text-secondary">
          No sentence changed. The risk factors read the same as last year.
        </p>
      ) : (
        <div className="flex max-w-[80ch] flex-col gap-2 text-body leading-relaxed text-secondary">
          {blocks.map((b, i) =>
            b.kind === "gap" ? (
              <p key={i} className="text-micro text-tertiary">
                ⋯ {b.count} unchanged paragraph{b.count === 1 ? "" : "s"}
              </p>
            ) : (
              <p key={i} className="[contain-intrinsic-size:auto_4rem] [content-visibility:auto]">
                {b.sentences.map((s, k) => (
                  <span key={k}>
                    {k > 0 && " "}
                    <Mark s={s} />
                  </span>
                ))}
              </p>
            ),
          )}
        </div>
      )}
      {diff.removed.length > 0 && (
        <section aria-label="Removed sentences" className="flex flex-col gap-2">
          <h3 className="text-dense font-medium text-primary">
            Removed since the 10-K filed {filedOn(diff.prior)} ({diff.removed.length})
          </h3>
          <ul className="flex max-w-[80ch] flex-col gap-1.5 text-body leading-relaxed text-secondary">
            {diff.removed.map((text, i) => (
              <li key={i}>
                <del className="rounded-chip bg-tint-down px-0.5 decoration-down">
                  <span aria-hidden className="mr-0.5 font-semibold text-down no-underline">
                    −
                  </span>
                  <span className="sr-only">Removed: </span>
                  {text}
                </del>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
