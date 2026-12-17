import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";

import { answered } from "../../api/problem";
import { usePreferences, useServices, useSession } from "../../app/context";
import { ArchiveButton, type ArchiveRequest } from "../../components/ArchiveButton";
import { SendProblemNote, useUnsavedGuard } from "../../components/form";
import { LoadedContent, Page, SAVED } from "../../components/page";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { FLEET_WRITERS, may } from "../../lib/permissions";
import { useForm } from "../../lib/useForm";
import {
  articleOf,
  emptyGoods,
  goodsField,
  goodsOf,
  goodsSchema,
  goodsValues,
  type Article,
  type Goods,
} from "./goods";
import { GoodsFields } from "./GoodsFields";
import { ARTICLES_KEY, useArticle } from "./queries";

const FORM_ID = "article-form";

/**
 * A new article (MA-01).
 *
 * @returns The page.
 */
export function NewArticlePage() {
  const { t } = useTranslation();
  const { api } = useServices();
  return (
    <ArticleEditor
      title={t("articles.new")}
      goods={emptyGoods()}
      save={async (article) => {
        answered(await api.POST("/v1/articles", { body: article }));
      }}
    />
  );
}

/**
 * One article: read it, change it or put it into the archive (MA-01).
 *
 * @returns The page.
 */
export function ArticlePage() {
  const { articleId = "" } = useParams();
  const { t } = useTranslation();
  const loaded = useArticle(articleId);
  const { api } = useServices();
  const queryClient = useQueryClient();
  const params = { path: { article_id: articleId } };
  const archive = useMutation({
    mutationFn: async () => {
      answered(await api.POST("/v1/articles/{article_id}/archive", { params }));
      await queryClient.invalidateQueries({ queryKey: ARTICLES_KEY });
    },
  });
  if (loaded.data === undefined) {
    return (
      <Page title={t("nav.articles")} back={{ to: "/articles", label: t("nav.articles") }}>
        <LoadedContent loaded={loaded}>{() => null}</LoadedContent>
      </Page>
    );
  }
  const { article, archived } = loaded.data;
  return (
    <ArticleEditor
      key={articleId}
      title={article.designation}
      goods={goodsOf(article)}
      archived={archived}
      archive={archive}
      save={async (changed) => {
        answered(await api.PUT("/v1/articles/{article_id}", { params, body: changed }));
      }}
    />
  );
}

interface ArticleEditorProps {
  title: string;
  goods: Goods;
  archived?: boolean;
  archive?: ArchiveRequest;
  save: (article: Article) => Promise<void>;
}

function ArticleEditor({ title, goods, archived = false, archive, save }: ArticleEditorProps) {
  const { t } = useTranslation();
  const system = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const mayWrite = useSession((s) => may(s.account, FLEET_WRITERS, null));
  const editable = mayWrite && !archived;
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  // What the form started from: a refetch in the background must not change it underneath.
  const [base] = useState(goods);
  const form = useForm({
    initial: goodsValues(base, system, language),
    schema: (values) => goodsSchema(values, { system, draft: false, base }),
    fieldOf: goodsField,
    send: async (changed) => {
      const article = articleOf(changed, "");
      if (article === null) {
        throw new Error("the form let an article without size or mass pass");
      }
      await save(article);
      release();
      await queryClient.invalidateQueries({ queryKey: ARTICLES_KEY });
      await navigate("/articles", { state: SAVED });
    },
  });
  const { dialog, release } = useUnsavedGuard(form.dirty);
  return (
    <Page
      title={title}
      back={{ to: "/articles", label: t("nav.articles") }}
      editor={{ state: form.dirty ? t("form.unsaved") : undefined }}
      actions={
        editable && (
          <>
            {archive && <ArchiveButton name={title} archive={archive} />}
            <Button type="submit" form={FORM_ID} loading={form.sending}>
              <Save aria-hidden="true" />
              {t("form.save")}
            </Button>
          </>
        )
      }
    >
      {archived && <Alert tone="info" title={t("form.archivedNote")} />}
      {!mayWrite && <Alert tone="info" title={t("form.readOnly")} />}
      <form id={FORM_ID} onSubmit={form.submit} noValidate inert={form.sending}>
        <fieldset disabled={!editable} className="min-w-0 space-y-6">
          <SendProblemNote problem={form.problem} />
          <GoodsFields
            values={form.values}
            onChange={form.set}
            error={form.error}
            draft={false}
            massLowKg={base.massLowKg}
            unNumber={base.rest.dangerous_goods?.un_number ?? null}
          />
        </fieldset>
      </form>
      {dialog}
    </Page>
  );
}
