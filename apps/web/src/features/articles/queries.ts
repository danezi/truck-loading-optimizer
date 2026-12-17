/** Articles from the API (MA-01). */
import { useQuery } from "@tanstack/react-query";

import { answered, ASK_AGAIN } from "../../api/problem";
import type { components } from "../../api/schema";
import { ASK_ON_OPENING, useLoaded, useRecord } from "../../api/useLoaded";
import { useServices } from "../../app/context";
import { RECORDS_SHOWN } from "../../components/page";

/** A stored article. */
export type StoredArticle = components["schemas"]["ArticleOut"];

/** Key of everything about articles in the query cache. */
export const ARTICLES_KEY = ["articles"] as const;

/**
 * The articles of the company.
 *
 * @param archived - Whether to show the archived ones too.
 * @returns Its state (see {@link useLoaded}).
 */
export function useArticles(archived = false) {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: [...ARTICLES_KEY, "list", archived],
      queryFn: async ({ signal }) => {
        const query = { limit: RECORDS_SHOWN, include_archived: archived };
        return answered(await api.GET("/v1/articles", { params: { query }, signal }));
      },
      ...ASK_AGAIN,
    }),
  );
}

/**
 * One article, archived or not.
 *
 * @param id - Id of the article.
 * @returns Its state (see {@link useLoaded}).
 */
export function useArticle(id: string) {
  const { api } = useServices();
  return useRecord(
    useQuery({
      queryKey: [...ARTICLES_KEY, id],
      queryFn: async ({ signal }) => {
        const params = { path: { article_id: id } };
        return answered(await api.GET("/v1/articles/{article_id}", { params, signal }));
      },
      ...ASK_AGAIN,
      ...ASK_ON_OPENING,
    }),
    id,
  );
}
