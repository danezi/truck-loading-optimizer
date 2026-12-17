import { ChevronRight, Package, Plus } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { usePreferences, useSession } from "../../app/context";
import {
  ArchivedSwitch,
  LoadedContent,
  MoreNote,
  Page,
  RECORDS_SHOWN,
  rowContentClass,
  rowLinkClass,
  rowListClass,
} from "../../components/page";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { FLEET_WRITERS, may } from "../../lib/permissions";
import { formatMass } from "../../lib/units";
import { goodsOf } from "./goods";
import { GoodsSize } from "./GoodsSize";
import { useArticles, type StoredArticle } from "./queries";

/**
 * The articles of the company (MA-01).
 *
 * @returns The page.
 */
export function ArticlesPage() {
  const { t } = useTranslation();
  const mayWrite = useSession((s) => may(s.account, FLEET_WRITERS, null));
  const [archived, setArchived] = useState(false);
  const loaded = useArticles(archived);
  const add = mayWrite ? (
    <Button asChild>
      <Link to="/articles/new">
        <Plus aria-hidden="true" />
        {t("articles.add")}
      </Link>
    </Button>
  ) : null;
  // An empty page has the button in its middle instead.
  const empty = loaded.data?.length === 0;
  return (
    <Page title={t("nav.articles")} actions={!empty && add}>
      <ArchivedSwitch checked={archived} onChange={setArchived} />
      <LoadedContent loaded={loaded}>
        {(articles) =>
          articles.length === 0 ? (
            <EmptyState
              icon={Package}
              title={t("articles.emptyTitle")}
              body={t("articles.emptyBody")}
              action={add}
            />
          ) : (
            <>
              <ul className={rowListClass}>
                {articles.map((stored) => (
                  <li key={stored.id}>
                    <ArticleRow stored={stored} />
                  </li>
                ))}
              </ul>
              <MoreNote shown={articles.length} limit={RECORDS_SHOWN} />
            </>
          )
        }
      </LoadedContent>
    </Page>
  );
}

function ArticleRow({ stored }: { stored: StoredArticle }) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const { article } = stored;
  const estimated = [article.mass_source, article.dimensions_source].includes("estimated");
  return (
    <Link to={`/articles/${stored.id}`} className={rowLinkClass}>
      <span className={rowContentClass}>
        <span className="min-w-0 flex-1 basis-48">
          <span className="block text-base font-medium break-words">{article.designation}</span>
          <span className="text-muted-foreground">{article.reference}</span>
        </span>
        <span className="text-muted-foreground">
          <GoodsSize goods={goodsOf(article)} />
        </span>
        <span className="text-muted-foreground">
          {formatMass(article.gross_mass_kg, units, language)}
        </span>
        {estimated && <Badge tone="warning">{t("source.estimated")}</Badge>}
        {stored.archived && <Badge>{t("form.archived")}</Badge>}
      </span>
      <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-muted-foreground" />
    </Link>
  );
}
