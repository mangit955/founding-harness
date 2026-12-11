import { useCallback } from "react";

import { orgApi } from "../api/org";
import { useAdminSession } from "./session";
import { Field, label, Loading, PageTitle, Row, Section, useLoad } from "./ui";

export function SettingsPage() {
  const { token } = useAdminSession();
  const { state } = useLoad(useCallback(() => orgApi.settings(token), [token]));
  return (
    <Loading state={state}>
      {(settings) => (
        <>
          <PageTitle>Settings</PageTitle>
          <section className="rise">
            <h2 className="mb-1.5 border-b border-line pb-2 text-[15px] font-semibold tracking-[-0.01em]">Org</h2>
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
                {permissions.map(label).join(", ")}
              </Row>
            ))}
          </Section>
        </>
      )}
    </Loading>
  );
}
