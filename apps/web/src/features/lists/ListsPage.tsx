import { ChevronRight, ClipboardList, Plus } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { usePreferences, useSession } from "../../app/context";
import {
  LoadedContent,
  MoreNote,
  Page,
  RECORDS_SHOWN,
  rowContentClass,
  rowLinkClass,
  rowListClass,
} from "../../components/page";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { LIST_WRITERS, may } from "../../lib/permissions";
import { useLists } from "./queries";

/**
 * The load lists of the company (LI-01).
 *
 * @returns The page.
 */
export function ListsPage() {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const mayWrite = useSession((s) => may(s.account, LIST_WRITERS));
  const number = new Intl.NumberFormat(language);
  const loaded = useLists();
  const add = mayWrite ? (
    <Button asChild>
      <Link to="/lists/new">
        <Plus aria-hidden="true" />
        {t("lists.add")}
      </Link>
    </Button>
  ) : null;
  // An empty page has the button in its middle instead.
  const empty = loaded.data?.length === 0;
  return (
    <Page title={t("nav.lists")} actions={!empty && add}>
      <LoadedContent loaded={loaded}>
        {(lists) =>
          lists.length === 0 ? (
            <EmptyState
              icon={ClipboardList}
              title={t("lists.emptyTitle")}
              body={t("lists.emptyBody")}
              action={add}
            />
          ) : (
            <>
              <ul className={rowListClass}>
                {lists.map((list) => (
                  <li key={list.id}>
                    <Link to={`/lists/${list.id}`} className={rowLinkClass}>
                      <span className={rowContentClass}>
                        <span className="min-w-0 flex-1 text-base font-medium break-words">
                          {list.name}
                        </span>
                        <span className="text-muted-foreground">
                          {t("lists.size", {
                            lines: number.format(list.lines),
                            units: number.format(list.units),
                          })}
                        </span>
                      </span>
                      <ChevronRight
                        aria-hidden="true"
                        className="size-5 shrink-0 text-muted-foreground"
                      />
                    </Link>
                  </li>
                ))}
              </ul>
              <MoreNote shown={lists.length} limit={RECORDS_SHOWN} />
            </>
          )
        }
      </LoadedContent>
    </Page>
  );
}
