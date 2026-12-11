import { useCallback, useState } from "react";
import { Link, useParams } from "react-router";

import { type DocumentUpload, type IngestStats, type KnowledgeSourceSummary, orgApi } from "../api/org";
import { useAdminSession } from "./session";
import { ErrorLine, link, Loading, PageTitle, primary, Row, Section, useAction, useLoad } from "./ui";

const MARKDOWN_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]*\.md$/;
const MAX_DOCUMENT_CHARS = 200_000;
const MAX_DOCUMENTS = 200;

export function KnowledgeSourceRows({ sources }: { sources: KnowledgeSourceSummary[] }) {
  return (
    <Section title="Knowledge Sources" empty={sources.length === 0}>
      {sources.map((source) => (
        <Row
          key={source.id}
          primary={<Link className={link} to={`/admin/knowledge/${source.id}`}>{source.name}</Link>}
          secondary={source.slug}
        >
          {source.document_count} documents
        </Row>
      ))}
    </Section>
  );
}

export function KnowledgeList() {
  const { token } = useAdminSession();
  const { state } = useLoad(useCallback(() => orgApi.knowledgeSources(token), [token]));
  return (
    <>
      <PageTitle>Knowledge</PageTitle>
      <Loading state={state}>{(sources) => <KnowledgeSourceRows sources={sources} />}</Loading>
    </>
  );
}

function nameProblems(files: File[]): string[] {
  const found: string[] = [];
  if (files.length > MAX_DOCUMENTS) found.push(`At most ${MAX_DOCUMENTS} files at once.`);
  for (const file of files) {
    if (!MARKDOWN_NAME.test(file.name)) {
      found.push(`${file.name}: use letters, digits, ".", "_" or "-" and end in lower-case ".md".`);
    }
  }
  return found;
}

function sizeProblems(uploads: DocumentUpload[]): string[] {
  return uploads
    .filter((upload) => upload.content.length > MAX_DOCUMENT_CHARS)
    .map((upload) => `${upload.path}: longer than ${MAX_DOCUMENT_CHARS.toLocaleString()} characters.`);
}

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

export function KnowledgeSourcePage() {
  const { token, me } = useAdminSession();
  const { id = "" } = useParams();
  const { state, reload } = useLoad(useCallback(() => orgApi.knowledgeSource(token, id), [token, id]));
  const [files, setFiles] = useState<File[]>([]);
  const [picker, setPicker] = useState(0);
  const [stats, setStats] = useState<IngestStats | null>(null);
  const { error, busy, run } = useAction(reload);

  const replace = () =>
    run(async () => {
      const badNames = nameProblems(files);
      if (badNames.length > 0) throw new Error(badNames.join(" "));
      const uploads = await Promise.all(files.map(async (file) => ({ path: file.name, content: await file.text() })));
      const tooLong = sizeProblems(uploads);
      if (tooLong.length > 0) throw new Error(tooLong.join(" "));
      setStats(await orgApi.replaceDocuments(token, id, uploads));
      setFiles([]);
      setPicker((n) => n + 1);
    });

  return (
    <Loading state={state}>
      {(source) => (
        <div className="flex flex-col gap-6">
          <Link to=".." relative="path" className="text-sm text-ink-3 hover:text-ink">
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
            <section className="rise">
              <h2 className="mb-1.5 border-b border-line pb-2 text-[15px] font-semibold tracking-[-0.01em]">Replace documents</h2>
              <ErrorLine error={error} />
              <div className="flex flex-col gap-3 py-3 text-sm">
                <p className="text-ink-2">
                  Choose the complete set of markdown files. Files with the same name are re-embedded only when they
                  changed; documents not in the set are removed. A Version freezes which sources an Agent uses, not
                  their content, so live Versions answer from the new documents on their next search, without a new
                  Evaluation Run.
                </p>
                <input
                  key={picker}
                  type="file"
                  accept=".md"
                  multiple
                  onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
                />
                <button type="button" className={`${primary} self-start`} disabled={busy || files.length === 0} onClick={() => void replace()}>
                  Replace with {plural(files.length, "file")}
                </button>
                {stats && (
                  <p role="status" className="text-ink-2">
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
