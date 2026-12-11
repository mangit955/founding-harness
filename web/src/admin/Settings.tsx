import { useCallback } from "react";

import { orgApi } from "../api/org";
import { useAdminSession } from "./session";
import { Field, Loading, Row, Section, label, useLoad } from "./ui";

export function SettingsPage() {
  const { token } = useAdminSession();
  const { state } = useLoad(useCallback(() => orgApi.settings(token), [token]));
  return (
    <Loading state={state}>
      {(settings) => (
        <>
          <section className="rounded-lg border border-slate-200 bg-white">
            <h2 className="border-b border-slate-200 px-4 py-2 text-sm font-semibold">Org</h2>
            <dl>
              <Field label="Name" value={settings.org.name} />
              <Field label="Slug" value={settings.org.slug} />
            </dl>
          </section>
          <Section title="Integrations (values are never shown)" empty={settings.integrations.length === 0}>
            {settings.integrations.map((item) => (
              <Row key={item.name} primary={item.name} secondary={item.detail}>
                {item.configured ? "configured ✓" : "not configured"}
              </Row>
            ))}
          </Section>
          <Section title="Catalog: models" empty={settings.models.length === 0}>
            {settings.models.map((model) => (
              <Row key={model.id} primary={model.label} secondary={model.id}>
                in Catalog
              </Row>
            ))}
          </Section>
          <Section title="Catalog: tools" empty={settings.tools.length === 0}>
            {settings.tools.map((tool) => (
              <Row key={tool.id} primary={tool.id} secondary={tool.side_effect ? "side effect" : "read only"}>
                {tool.allowed_principals.join(", ")}
              </Row>
            ))}
          </Section>
          <Section title="Catalog: skills" empty={settings.skills.length === 0}>
            {settings.skills.map((skill) => (
              <Row key={skill.id} primary={label(skill.id)} secondary={skill.id}>
                needs {skill.required_tools.join(", ") || "no tools"}
              </Row>
            ))}
          </Section>
          <Section title="Roles" empty={false}>
            {Object.entries(settings.roles).map(([role, permissions]) => (
              <Row key={role} primary={role} secondary="">
                {permissions.join(", ").replaceAll("_", " ")}
              </Row>
            ))}
          </Section>
        </>
      )}
    </Loading>
  );
}
