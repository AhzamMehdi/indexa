"use client";

import { useState } from "react";
import { buildCommand, getCommand, optionHelp, optionsFor, type Values } from "@/lib/commands";
import type { Option } from "@/lib/data";
import { useSite } from "@/lib/store";
import { CommandBar } from "./Copy";

/** The command at the top of its page, rewritten as options are chosen. */
export function Builder({ slug }: { slug: string }) {
  const command = getCommand(slug)!;
  const { fill } = useSite();
  const start: Values = command.start ?? {};
  const [values, setValues] = useState<Values>(start);
  const options = optionsFor(command);
  const changed = JSON.stringify(values) !== JSON.stringify(start);
  const set = (name: string, value: string | boolean) =>
    setValues((old) => {
      const next = { ...old, [name]: value };
      if (value === "" || value === false) delete next[name];
      return next;
    });

  return (
    <>
      <div className="sticky-bar">
        <CommandBar cmd={buildCommand(command, values)} large />
      </div>
      {options.length > 0 && (
        <section aria-labelledby="options">
          <div className="section-head">
            <h2 id="options">Options</h2>
            {changed && (
              <button type="button" className="link" onClick={() => setValues(start)}>Reset options</button>
            )}
          </div>
          <p>Choose what you need. The command above updates as you go.</p>
          <div className="options">
            {options.map((o) => (
              <OptionRow
                key={o.name}
                option={o}
                value={values[o.name]}
                fill={fill}
                suggestions={command.suggest?.[o.name]}
                onChange={(v) => set(o.name, v)}
              />
            ))}
          </div>
        </section>
      )}
    </>
  );
}

function OptionRow({ option: o, value, fill, suggestions, onChange }: {
  option: Option;
  value: string | boolean | undefined;
  fill: (text: string) => string;
  suggestions?: string[];
  onChange: (value: string | boolean) => void;
}) {
  const id = `option-${o.name}`;
  const text = typeof value === "string" ? fill(value) : "";
  let control;
  if (!o.takesValue) {
    control = <input id={id} type="checkbox" checked={value === true} onChange={(e) => onChange(e.target.checked)} />;
  } else if (o.choices || (suggestions && !o.repeatable && o.name !== "pack")) {
    control = (
      <select id={id} value={text} onChange={(e) => onChange(e.target.value)}>
        <option value="">Not set</option>
        {(o.choices ?? suggestions!).map((c) => <option key={c}>{c}</option>)}
      </select>
    );
  } else {
    control = (
      <>
        <input
          id={id}
          value={text}
          onChange={(e) => onChange(e.target.value)}
          list={suggestions && !o.repeatable ? `${id}-list` : undefined}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          aria-describedby={`${id}-help`}
        />
        {suggestions && !o.repeatable && (
          <datalist id={`${id}-list`}>{suggestions.map((s) => <option key={s} value={s} />)}</datalist>
        )}
      </>
    );
  }
  return (
    <div className="option" data-check={!o.takesValue}>
      <label htmlFor={id}>
        <code>{o.flag ?? o.name.replace(/_/g, " ")}</code>
        {o.short && <code className="short">{o.short}</code>}
      </label>
      <p id={`${id}-help`}>
        {optionHelp(o)}
        {o.repeatable && ". Separate several with commas"}
      </p>
      <div className="control">{control}</div>
    </div>
  );
}
