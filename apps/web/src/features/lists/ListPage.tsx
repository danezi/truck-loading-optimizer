import { useQueryClient } from "@tanstack/react-query";
import {
  Calculator,
  FileUp,
  LayoutList,
  Package,
  PackagePlus,
  Plus,
  Save,
  Trash2,
  Undo2,
} from "lucide-react";
import { useEffect, useRef, useState, type Ref } from "react";
import { flushSync } from "react-dom";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { answered, ApiProblem } from "../../api/problem";
import { usePreferences, useServices, useSession } from "../../app/context";
import { SendProblemNote, useUnsavedGuard } from "../../components/form";
import { LoadedContent, Page, rowListClass, SAVED } from "../../components/page";
import { Alert } from "../../components/ui/alert";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card } from "../../components/ui/card";
import { EmptyState } from "../../components/ui/empty-state";
import { Field } from "../../components/ui/field";
import { Input } from "../../components/ui/input";
import { StopMark } from "../../components/ui/stop-mark";
import { LIST_WRITERS, may, PLAN_WRITERS } from "../../lib/permissions";
import { formatMass } from "../../lib/units";
import type { SendProblem } from "../../lib/useForm";
import { goodsOf, type Goods, type MassEstimate } from "../articles/goods";
import { GoodsSize } from "../articles/GoodsSize";
import { useArticles } from "../articles/queries";
import { Findings } from "./Findings";
import { ImportDialog } from "./ImportDialog";
import { FIX_FIELD, LineDialog, type FocusField } from "./LineDialog";
import {
  draftOf,
  EMPTY_LIST,
  issuesOf,
  newRow,
  toneOf,
  totalsOf,
  withImport,
  withRow,
  type Finding,
  type Issue,
  type LineIssueCode,
  type ListDraft,
  type Row,
} from "./list";
import { PickDialog, type Chosen, type PickDialogProps } from "./PickDialog";
import { checkQuery, LISTS_KEY, useList, useListCheck } from "./queries";
import { OpeningsEditor } from "./OpeningsEditor";
import { SecuringEditor } from "./SecuringEditor";
import { StopsEditor } from "./StopsEditor";
import { useCommonGoods } from "./useCommonGoods";
import { useStopName } from "./useStopName";

/**
 * A new load list (LI-01).
 *
 * @returns The page.
 */
export function NewListPage() {
  return <ListEditor id={null} initial={EMPTY_LIST} findings={[]} />;
}

/**
 * One load list: read it and change it at any time (LI-01, LI-06).
 *
 * @returns The page.
 */
export function ListPage() {
  const { listId = "" } = useParams();
  const { t } = useTranslation();
  const loaded = useList(listId);
  if (loaded.data === undefined) {
    return (
      <Page title={t("nav.lists")} back={{ to: "/lists", label: t("nav.lists") }}>
        <LoadedContent loaded={loaded}>{() => null}</LoadedContent>
      </Page>
    );
  }
  const { load_list, findings } = loaded.data;
  return <ListEditor key={listId} id={listId} initial={draftOf(load_list)} findings={findings} />;
}

/** What is open on top of the list. */
type Opened =
  | { what: "line"; row: Row; isNew: boolean; focus: FocusField; queue?: Queue }
  | { what: "items" | "articles" | "import" };

/** Lines with the same finding, put right one after the other. */
interface Queue {
  code: LineIssueCode;
  /** The lines still to come. */
  ids: readonly string[];
  total: number;
}

/** What just happened to the list. */
interface Said {
  text: string;
  /** The list before it, to go back to. */
  before?: ListDraft;
}

const TONE_RANK = ["danger", "warning", "info"] as const;

interface ListEditorProps {
  /** Id of the stored list, or `null` for a new one. */
  id: string | null;
  initial: ListDraft;
  /** Findings stored with the list, for those who may not have it checked again. */
  findings: readonly Finding[];
}

function ListEditor({ id, initial, findings }: ListEditorProps) {
  const { t } = useTranslation();
  const { api } = useServices();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const editable = useSession((s) => may(s.account, LIST_WRITERS));
  const mayPlan = useSession((s) => may(s.account, PLAN_WRITERS));
  // What the editor started from: a refetch in the background must not change it underneath.
  const [first] = useState(initial);
  const [draft, setDraft] = useState(first);
  const [opened, setOpened] = useState<Opened | null>(null);
  const [notice, setNotice] = useState<Said | null>(null);
  const [attempted, setAttempted] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<SendProblem | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const statusRef = useRef<HTMLDivElement>(null);
  const linesRef = useRef<HTMLUListElement>(null);
  const inStatus = useRef(false);
  const stopName = useStopName();
  const { check, checking, error, retry } = useListCheck(draft, editable);
  const { dialog, release } = useUnsavedGuard(draft !== first);

  const issues = issuesOf(draft, editable ? (check?.findings ?? []) : findings);
  const blocking = issues.filter((issue) => issue.blocking).length;
  const nameError = attempted && draft.name.trim() === "" ? t("form.error.required") : undefined;

  const change = (next: ListDraft, said: Said | null = null) => {
    setDraft(next);
    setNotice(said);
    setProblem(null);
    setAttempted(false);
  };

  useEffect(() => {
    // A finding that is put right takes its button with it: the focus stays with the findings.
    if (inStatus.current && document.activeElement === document.body) {
      statusRef.current?.focus({ preventScroll: true });
    }
  });

  const openLine = (row: Row) => {
    const first = issues.find(({ lineId, code }) => lineId === row.id && code in FIX_FIELD);
    const code = first?.blocking === true ? (first.code as LineIssueCode) : null;
    const focus = code === null ? "designation" : FIX_FIELD[code];
    setOpened({ what: "line", row, isNew: false, focus });
  };

  // The next line with the same finding that is still in the list.
  const openNext = ({ rows }: ListDraft, { code, ids, total }: Queue) => {
    const row = rows.find(({ id }) => id === ids[0]);
    setOpened(
      row === undefined
        ? null
        : {
            what: "line",
            row,
            isNew: false,
            focus: FIX_FIELD[code],
            queue: { code, ids: ids.slice(1), total },
          },
    );
  };

  const remove = (row: Row) => {
    const index = draft.rows.indexOf(row);
    const rows = draft.rows.filter((r) => r !== row);
    flushSync(() => {
      change(
        { ...draft, rows },
        { text: t("lists.removed", { name: row.goods.designation }), before: draft },
      );
    });
    // The next line takes the place, and the focus, of the one that is gone.
    const next = linesRef.current?.children[Math.min(index, rows.length - 1)];
    (next?.querySelector("button") ?? statusRef.current)?.focus();
  };

  const save = async () => {
    setAttempted(true);
    setProblem(null);
    if (draft.name.trim() === "") {
      nameRef.current?.focus();
      return;
    }
    setSaving(true);
    try {
      // The answer for exactly these lines, whatever the screen shows at the moment.
      const { list, findings: found } = await queryClient.query(checkQuery(api, draft));
      if (list === null || issuesOf(draft, found).some((issue) => issue.blocking)) {
        statusRef.current?.focus();
        return;
      }
      const body = { ...list, name: draft.name.trim() };
      const saved =
        id === null
          ? answered(await api.POST("/v1/load-lists", { body }))
          : answered(
              await api.PUT("/v1/load-lists/{list_id}", {
                params: { path: { list_id: id } },
                body,
              }),
            );
      release();
      await queryClient.invalidateQueries({ queryKey: LISTS_KEY });
      await navigate("/lists", { state: { ...SAVED, id: saved.id } });
    } catch (failure) {
      setProblem({
        error: failure,
        rest: failure instanceof ApiProblem ? failure.details : [],
      });
    } finally {
      setSaving(false);
    }
  };

  const addAll = (chosen: readonly Chosen[], stopId: string | null) => {
    const next = chosen.reduce<ListDraft>(
      (list, { goods, quantity }) => withRow(list, { ...newRow(list, goods), quantity, stopId }),
      draft,
    );
    const index = draft.stops.findIndex(({ id }) => id === stopId);
    const stop = draft.stops[index];
    change(next, {
      text:
        stop === undefined
          ? t("lists.added", { lines: chosen.length })
          : t("lists.addedTo", { lines: chosen.length, stop: stopName(stop, index) }),
      before: draft,
    });
    setOpened(null);
  };

  const state =
    blocking > 0
      ? t("lists.toFix", { findings: blocking })
      : draft === first
        ? undefined
        : t("form.unsaved");

  return (
    <Page
      title={first.name || t("lists.new")}
      back={{ to: "/lists", label: t("nav.lists") }}
      editor={{
        state: editable ? state : undefined,
        notice: notice && (
          <span className="flex min-h-11 flex-wrap items-center gap-x-2">
            {notice.text}
            {notice.before && (
              <Button
                variant="ghost"
                onClick={() => {
                  change(notice.before ?? draft);
                  statusRef.current?.focus();
                }}
              >
                <Undo2 aria-hidden="true" />
                {t("form.undo")}
              </Button>
            )}
          </span>
        ),
      }}
      actions={
        <>
          {/* A plan is computed from the stored list, so only once every change is saved (P1.51). */}
          {mayPlan && id !== null && draft === first && (
            <Button asChild variant="secondary">
              <Link to={`/plans/new?list=${encodeURIComponent(id)}`}>
                <Calculator aria-hidden="true" />
                {t("lists.computePlan")}
              </Link>
            </Button>
          )}
          {editable && (
            <Button loading={saving} onClick={() => void save()}>
              <Save aria-hidden="true" />
              {t("form.save")}
            </Button>
          )}
        </>
      }
    >
      {!editable && <Alert tone="info" title={t("form.readOnly")} />}
      <SendProblemNote problem={problem} />
      {/* Nothing can be changed while the list is sent: the change would miss the request. */}
      <div inert={saving} className="space-y-6">
        <Card className="p-4 shadow-panel sm:p-6">
          <Field label={t("lists.name")} error={nameError}>
            {(control) => (
              <Input
                {...control}
                ref={nameRef}
                value={draft.name}
                maxLength={120}
                readOnly={!editable}
                autoComplete="off"
                onChange={(event) => {
                  change({ ...draft, name: event.target.value });
                }}
              />
            )}
          </Field>
        </Card>

        {editable && (
          <div className="flex flex-wrap gap-3">
            <Button
              variant="secondary"
              onClick={() => {
                setOpened({ what: "line", row: newRow(draft), isNew: true, focus: "designation" });
              }}
            >
              <Plus aria-hidden="true" />
              {t("lists.addLine")}
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                setOpened({ what: "items" });
              }}
            >
              <PackagePlus aria-hidden="true" />
              {t("lists.addItems")}
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                setOpened({ what: "articles" });
              }}
            >
              <Package aria-hidden="true" />
              {t("lists.addArticles")}
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                setOpened({ what: "import" });
              }}
            >
              <FileUp aria-hidden="true" />
              {t("lists.import")}
            </Button>
          </div>
        )}

        <div
          ref={statusRef}
          tabIndex={-1}
          className="space-y-4 outline-none"
          onFocus={() => {
            inStatus.current = true;
          }}
          onBlur={({ currentTarget, relatedTarget }) => {
            if (relatedTarget !== null) {
              inStatus.current = currentTarget.contains(relatedTarget);
            }
          }}
        >
          <p role="status" className="text-sm text-muted-foreground empty:hidden">
            {[
              editable && draft.rows.length > 0 && error === null && checking
                ? t("quality.checking")
                : null,
              editable &&
              draft.rows.length > 0 &&
              error === null &&
              !checking &&
              issues.length === 0
                ? t("quality.clean")
                : null,
            ]
              .filter(Boolean)
              .join(" ")}
          </p>
          {attempted && draft.rows.length === 0 && (
            <Alert tone="danger" title={t("lists.noLines")} />
          )}
          {attempted && blocking > 0 && (
            <Alert tone="danger" title={t("quality.notSaved", { findings: blocking })} />
          )}
          {error !== null && (
            <Alert
              tone="warning"
              title={t("quality.failed")}
              action={
                <Button variant="secondary" loading={checking} onClick={retry}>
                  {t("problem.retry")}
                </Button>
              }
            >
              {error instanceof ApiProblem &&
                error.details.slice(0, 5).map((detail) => (
                  <p key={`${detail.path} ${detail.message}`} lang="en">
                    {detail.message}
                  </p>
                ))}
            </Alert>
          )}
          {issues.length > 0 && (
            <Findings
              issues={issues}
              rows={draft.rows}
              {...(editable
                ? {
                    onFix: (lineId, code, others) => {
                      openNext(draft, { code, ids: [lineId, ...others], total: others.length + 1 });
                    },
                    onConfirmOrder: () => {
                      change({ ...draft, stopsAssumed: false });
                      statusRef.current?.focus();
                    },
                  }
                : {})}
            />
          )}
        </div>

        {draft.rows.length === 0 ? (
          <EmptyState
            icon={LayoutList}
            title={t("lists.noLinesTitle")}
            body={t("lists.noLinesBody")}
          />
        ) : (
          <Lines
            draft={draft}
            issues={issues}
            estimates={check?.estimates}
            listRef={linesRef}
            {...(editable ? { onEdit: openLine, onRemove: remove } : {})}
          />
        )}
        {(editable || draft.stops.length > 0) && (
          <StopsEditor
            draft={draft}
            editable={editable}
            onChange={(next, removed) => {
              change(
                next,
                removed === undefined
                  ? null
                  : { text: t("lists.removed", { name: removed }), before: draft },
              );
            }}
          />
        )}
        {(editable ||
          draft.loadingOpenings != null ||
          draft.stops.some(({ openings }) => openings != null)) && (
          <OpeningsEditor
            draft={draft}
            editable={editable}
            onChange={(next) => {
              change(next, null);
            }}
          />
        )}
        <SecuringEditor
          draft={draft}
          editable={editable}
          onChange={(next) => {
            change(next, null);
          }}
        />
      </div>

      {opened?.what === "line" && (
        <LineDialog
          key={opened.row.id}
          row={opened.row}
          isNew={opened.isNew}
          stops={draft.stops}
          issues={issues.filter(({ lineId }) => lineId === opened.row.id)}
          focus={opened.focus}
          step={
            opened.queue && opened.queue.total > 1
              ? { now: opened.queue.total - opened.queue.ids.length, total: opened.queue.total }
              : undefined
          }
          returnFocus={() => statusRef.current}
          onSave={(row) => {
            const next = withRow(draft, row);
            change(next);
            if (opened.queue) {
              openNext(next, opened.queue);
            } else {
              setOpened(null);
            }
          }}
          onClose={() => {
            setOpened(null);
          }}
        />
      )}
      {opened?.what === "items" && (
        <ItemsDialog
          stops={draft.stops}
          onAdd={addAll}
          onClose={() => {
            setOpened(null);
          }}
        />
      )}
      {opened?.what === "articles" && (
        <ArticlesDialog
          stops={draft.stops}
          onAdd={addAll}
          onClose={() => {
            setOpened(null);
          }}
        />
      )}
      {opened?.what === "import" && (
        <ImportDialog
          onImport={(completion, fileName) => {
            const next = withImport(draft, completion, fileName);
            change(next, {
              text: t("lists.added", { lines: next.rows.length - draft.rows.length }),
              before: draft,
            });
            setOpened(null);
          }}
          onClose={() => {
            setOpened(null);
          }}
        />
      )}
      {dialog}
    </Page>
  );
}

type ChooseProps = Pick<PickDialogProps, "stops" | "onAdd" | "onClose">;

function ItemsDialog(props: ChooseProps) {
  const { t } = useTranslation();
  return (
    <PickDialog
      title={t("lists.addItems")}
      description={t("pick.itemsBody")}
      empty={t("pick.none")}
      picks={useCommonGoods()}
      {...props}
    />
  );
}

function ArticlesDialog(props: ChooseProps) {
  const { t } = useTranslation();
  const articles = useArticles();
  return (
    <PickDialog
      title={t("lists.addArticles")}
      description={t("pick.articlesBody")}
      empty={t("articles.emptyTitle")}
      picks={{
        ...articles,
        data: articles.data?.map(({ id, article }) => ({ id, goods: goodsOf(article) })),
      }}
      {...props}
    />
  );
}

interface LinesProps {
  draft: ListDraft;
  issues: readonly Issue[];
  estimates: ReadonlyMap<string, MassEstimate> | undefined;
  listRef: Ref<HTMLUListElement>;
  onEdit?: (row: Row) => void;
  onRemove?: (row: Row) => void;
}

// Columns of their own where there is room, so that figures can be compared down the list.
const lineClass =
  "flex min-h-14 min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2 " +
  "md:grid md:grid-cols-[minmax(0,1fr)_3.25rem_9.5rem_7.5rem_1.75rem_7.75rem] md:gap-x-3";

function Lines({ draft, issues, estimates, listRef, onEdit, onRemove }: LinesProps) {
  const { t } = useTranslation();
  const stopName = useStopName();
  const places = new Map(draft.stops.map((stop, index) => [stop.id, { stop, index }]));
  return (
    <section aria-label={t("lists.lines")} className="space-y-2">
      <Totals draft={draft} estimates={estimates} />
      <ul ref={listRef} aria-label={t("lists.lines")} className={rowListClass}>
        {draft.rows.map((row) => {
          const place = places.get(row.stopId ?? "");
          const tones = issues.filter(({ lineId }) => lineId === row.id).map(toneOf);
          const tone = TONE_RANK.find((rank) => tones.includes(rank));
          const content = (
            <>
              <span className="min-w-0 flex-1 basis-40 text-base font-medium break-words">
                {row.goods.designation}
              </span>
              <span className="text-muted-foreground md:text-right">
                {t("lists.pieces", { pieces: row.quantity })}
              </span>
              <span className="text-muted-foreground md:text-right">
                <GoodsSize goods={row.goods} />
              </span>
              <span className="text-muted-foreground md:text-right">
                <Weight goods={row.goods} estimate={estimates?.get(row.id)} />
              </span>
              <span className="flex items-center empty:max-md:hidden">
                {place && (
                  <>
                    <StopMark number={place.index + 1} />
                    <span className="sr-only">
                      {t("line.stop")} {stopName(place.stop, place.index)}
                    </span>
                  </>
                )}
              </span>
              <span className="empty:max-md:hidden">
                {tone && <Badge tone={tone}>{t(`quality.${tone}`)}</Badge>}
              </span>
            </>
          );
          return (
            <li
              key={row.id}
              // Long lists: what is off the screen is not drawn.
              className="flex items-stretch text-sm [contain-intrinsic-size:auto_3.5rem] [content-visibility:auto]"
            >
              {onEdit ? (
                <button
                  type="button"
                  className={`${lineClass} text-left transition-colors duration-[var(--duration-fast)] ease-standard hover:bg-accent focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring active:bg-accent`}
                  onClick={() => {
                    onEdit(row);
                  }}
                >
                  <span className="sr-only">{t("lists.edit")}</span>
                  {content}
                </button>
              ) : (
                <div className={lineClass}>{content}</div>
              )}
              {onRemove && (
                <Button
                  variant="ghost"
                  size="icon"
                  className="m-1 self-center"
                  aria-label={t("lists.remove", { name: row.goods.designation })}
                  onClick={() => {
                    onRemove(row);
                  }}
                >
                  <Trash2 aria-hidden="true" />
                </Button>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Totals({ draft, estimates }: Pick<LinesProps, "draft" | "estimates">) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const number = new Intl.NumberFormat(language);
  const { pieces, massKg, estimated } = totalsOf(draft, estimates);
  const size = t("lists.size", {
    lines: number.format(draft.rows.length),
    units: number.format(pieces),
  });
  if (massKg === null) {
    return <p className="px-1 text-sm">{size}</p>;
  }
  const mass = formatMass(massKg, units, language);
  return (
    <p className="px-1 text-sm">
      {size} · {t(estimated ? "lists.massUpTo" : "lists.mass", { mass })}
    </p>
  );
}

function Weight({ goods, estimate }: { goods: Goods; estimate: MassEstimate | undefined }) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const high = goods.massKg ?? estimate?.highKg;
  const low = goods.massKg === null ? estimate?.lowKg : goods.massLowKg;
  if (high === undefined) {
    return t("goods.noMass");
  }
  return low === null || low === undefined
    ? formatMass(high, units, language)
    : t("goods.estimatedMass", {
        low: formatMass(low, units, language),
        high: formatMass(high, units, language),
      });
}
