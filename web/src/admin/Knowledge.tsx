import { useCallback, useState } from "react";
import { Link, useParams } from "react-router";

import { type IngestStats, orgApi } from "../api/org";
import { useAdminSession } from "./session";
import { ErrorLine, Loading, Row, Section, primary, useAction, useLoad } from "./ui";

export function KnowledgeList() {
  const { token } = useAdminSession();
  const { state } = useLoad(useCallback(() => orgApi.knowledgeSources(token), [token]));
  return (
    <Loading state={state}>
      {(sources) => (
        <Section title="Knowledge Sources" empty={sources.length === 0}>
          {sources.map((source) => (
            <Row
              key={source.id}
              primary={<Link className="text-indigo-700 underline" to={source.id}>{source.name}</Link>}
              secondary={source.slug}
            >
              {source.document_count} documents
            </Row>
          ))}
        </Section>
      )}
    </Loading>
  );
}

export function KnowledgeSourcePage() {
  const { token, me } = useAdminSession();
  const { id = "" } = useParams();
  const { state, reload } = useLoad(useCallback(() => orgApi.knowledgeSource(token, id), [token, id]));
  const [files, setFiles] = useState<File[]>([]);
  const [stats, setStats] = useState<IngestStats | null>(null);
  const { error, busy, run } = useAction(reload);

  const replace = () =>
    run(async () => {
      const documents = await Promise.all(files.map(async (file) => ({ path: file.name, content: await file.text() })));
      setStats(await orgApi.replaceDocuments(token, id, documents));
      setFiles([]);
    });

  return (
    <Loading state={state}>
      {(source) => (
        <div className="flex flex-col gap-6">
          <Link to=".." relative="path" className="text-sm text-indigo-700 underline">
            ← Knowledge
          </Link>
          <Section title={`${source.name} (${source.slug})`} empty={source.documents.length === 0}>
            {source.documents.map((doc) => (
              <Row key={doc.path} primary={doc.title} secondary={doc.path}>
                markdown
              </Row>
            ))}
          </Section>
          {me.permissions.includes("ingest_knowledge") && (
            <section className="rounded-lg border border-slate-200 bg-white">
              <h2 className="border-b border-slate-200 px-4 py-2 text-sm font-semibold">Replace documents</h2>
              <ErrorLine error={error} />
              <div className="flex flex-col gap-3 px-4 py-3 text-sm">
                <p className="text-slate-600">
                  Choose the complete set of markdown files. Files with the same name are re-embedded only when they
                  changed; documents not in the set are removed. Agents that use this source see the change on their
                  next search, including live Versions.
                </p>
                <input
                  type="file"
                  accept=".md"
                  multiple
                  onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
                />
                <button type="button" className={`${primary} self-start`} disabled={busy || files.length === 0} onClick={() => void replace()}>
                  Replace with {files.length} files
                </button>
                {stats && (
                  <p role="status" className="text-slate-700">
                    {stats.added} added, {stats.updated} updated, {stats.unchanged} unchanged, {stats.removed} removed.
                  </p>
                )}
              </div>
            </section>
          )}
        </div>
      )}
    </Loading>
  );
}
