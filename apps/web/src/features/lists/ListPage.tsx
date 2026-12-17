import { useQueryClient } from "@tanstack/react-query";
import { FileUp, LayoutList, Package, PackagePlus, Plus, Save, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";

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
import { LIST_WRITERS, may } from "../../lib/permissions";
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
  withImport,
  withRow,
  type Finding,
  type Issue,
  type ListDraft,
  type Row,
} from "./list";
import { PickDialog } from "./PickDialog";
import { checkQuery, LISTS_KEY, useList, useListCheck } from "./queries";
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
  | { what: "line"; row: Row; isNew: boolean; focus: FocusField }
  | { what: "items" | "articles" | "import" };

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
  // What the editor started from: a refetch in the background must not change it underneath.
  const [first] = useState(initial);
  const [draft, setDraft] = useState(first);
  const [opened, setOpened] = useState<Opened | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [attempted, setAttempted] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<SendProblem | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const statusRef = useRef<HTMLDivElement>(null);
  const { check, checking, error, retry } = useListCheck(draft, editable);
  const { dialog, release } = useUnsavedGuard(draft !== first);

  const issues = issuesOf(draft, editable ? (check?.findings ?? []) : findings);
  const blocking = issues.filter((issue) => issue.blocking).length;
  const nameError = attempted && draft.name.trim() === "" ? t("form.error.required") : undefined;

  const change = (next: ListDraft, said: string | null = null) => {
    setDraft(next);
    setNotice(said);
    setProblem(null);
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

  const addAll = (chosen: readonly { goods: Goods; quantity: number }[]) => {
    const next = chosen.reduce<ListDraft>(
      (list, { goods, quantity }) => withRow(list, { ...newRow(list, goods), quantity }),
      draft,
    );
    change(next, t("lists.added", { lines: chosen.length }));
    setOpened(null);
  };

  return (
    <Page
      title={first.name || t("lists.new")}
      back={{ to: "/lists", label: t("nav.lists") }}
      actions={
        editable && (
          <Button loading={saving} onClick={() => void save()}>
            <Save aria-hidden="true" />
            {t("form.save")}
          </Button>
        )
      }
    >
      {!editable && <Alert tone="info" title={t("form.readOnly")} />}
      <SendProblemNote problem={problem} />
      <Card className="p-4 shadow-panel sm:p-6">
        <Field label={t("lists.name")} error={nameError}>
          {(control) => (
            <Input
              {...control}
              ref={nameRef}
              value={draft.name}
              maxLength={120}
              disabled={!editable}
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

      <div ref={statusRef} tabIndex={-1} className="space-y-4 outline-none">
        <p role="status" className="text-sm text-muted-foreground empty:hidden">
          {[
            notice,
            editable && draft.rows.length > 0 && error === null && checking
              ? t("quality.checking")
              : null,
            editable && draft.rows.length > 0 && error === null && !checking && issues.length === 0
              ? t("quality.clean")
              : null,
          ]
            .filter(Boolean)
            .join(" ")}
        </p>
        {attempted && draft.rows.length === 0 && <Alert tone="danger" title={t("lists.noLines")} />}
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
                  onFix: (lineId, code) => {
                    const row = draft.rows.find((r) => r.id === lineId);
                    if (row) {
                      setOpened({ what: "line", row, isNew: false, focus: FIX_FIELD[code] });
                    }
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
          {...(editable
            ? {
                onEdit: (row) => {
                  setOpened({ what: "line", row, isNew: false, focus: "designation" });
                },
                onRemove: (row) => {
                  change(
                    { ...draft, rows: draft.rows.filter((r) => r.id !== row.id) },
                    t("lists.removed", { name: row.goods.designation }),
                  );
                  statusRef.current?.focus();
                },
              }
            : {})}
        />
      )}
      {(editable || draft.stops.length > 0) && (
        <StopsEditor draft={draft} editable={editable} onChange={change} />
      )}

      {opened?.what === "line" && (
        <LineDialog
          row={opened.row}
          isNew={opened.isNew}
          stops={draft.stops}
          focus={opened.focus}
          onSave={(row) => {
            change(withRow(draft, row));
            setOpened(null);
          }}
          onClose={() => {
            setOpened(null);
          }}
        />
      )}
      {opened?.what === "items" && (
        <ItemsDialog
          onAdd={addAll}
          onClose={() => {
            setOpened(null);
          }}
        />
      )}
      {opened?.what === "articles" && (
        <ArticlesDialog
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
            change(next, t("lists.added", { lines: next.rows.length - draft.rows.length }));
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

interface ChooseProps {
  onAdd: (chosen: readonly { goods: Goods; quantity: number }[]) => void;
  onClose: () => void;
}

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
  onEdit?: (row: Row) => void;
  onRemove?: (row: Row) => void;
}

function Lines({ draft, issues, estimates, onEdit, onRemove }: LinesProps) {
  const { t } = useTranslation();
  const stopName = useStopName();
  const blocked = new Set(issues.filter((i) => i.blocking).map((i) => i.lineId));
  const doubtful = new Set(issues.map((i) => i.lineId));
  const places = new Map(draft.stops.map((stop, index) => [stop.id, { stop, index }]));
  return (
    <ul aria-label={t("lists.lines")} className={rowListClass}>
      {draft.rows.map((row) => {
        const place = places.get(row.stopId ?? "");
        const content = (
          <>
            <span className="min-w-0 flex-1 basis-40 text-base font-medium break-words">
              {row.goods.designation}
            </span>
            <span className="text-muted-foreground">
              {t("lists.pieces", { pieces: row.quantity })}
            </span>
            <span className="text-muted-foreground">
              <GoodsSize goods={row.goods} />
            </span>
            <span className="text-muted-foreground">
              <Weight goods={row.goods} estimate={estimates?.get(row.id)} />
            </span>
            {place && (
              <span className="flex items-center gap-2">
                <StopMark number={place.index + 1} />
                <span className="sr-only">
                  {t("line.stop")} {stopName(place.stop, place.index)}
                </span>
              </span>
            )}
            {doubtful.has(row.id) && (
              <Badge tone={blocked.has(row.id) ? "danger" : "warning"}>
                {t(blocked.has(row.id) ? "quality.blocking" : "quality.warning")}
              </Badge>
            )}
          </>
        );
        const looks =
          "flex min-h-14 min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2";
        return (
          <li
            key={row.id}
            // Long lists: what is off the screen is not drawn.
            className="flex items-stretch text-sm [contain-intrinsic-size:auto_3.5rem] [content-visibility:auto]"
          >
            {onEdit ? (
              <button
                type="button"
                className={`${looks} text-left transition-colors duration-[var(--duration-fast)] ease-standard hover:bg-accent focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring active:bg-accent`}
                onClick={() => {
                  onEdit(row);
                }}
              >
                <span className="sr-only">{t("lists.edit")}</span>
                {content}
              </button>
            ) : (
              <div className={looks}>{content}</div>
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
  );
}

function Weight({ goods, estimate }: { goods: Goods; estimate: MassEstimate | undefined }) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  if (goods.massKg !== null) {
    return formatMass(goods.massKg, units, language);
  }
  return estimate === undefined
    ? t("goods.noMass")
    : t("goods.estimatedMass", {
        low: formatMass(estimate.lowKg ?? estimate.highKg, units, language),
        high: formatMass(estimate.highKg, units, language),
      });
}
