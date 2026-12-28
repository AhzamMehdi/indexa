"use client";

import { activateLine, INSTALL_STEPS, OS_NAMES, type Os } from "@/lib/install";
import { useOs } from "@/lib/store";
import { CodeBlock } from "./Copy";
import SegmentedControl from "./vendor/arc/segmented-control";

export function OsSwitch() {
  const [os, setOs] = useOs();
  return (
    <SegmentedControl
      label="Your operating system"
      value={os}
      onValueChange={(value) => setOs(value as Os)}
      options={(Object.keys(OS_NAMES) as Os[]).map((id) => ({ value: id, label: OS_NAMES[id] }))}
    />
  );
}

export function InstallSteps({ heading: Heading = "h3" }: { heading?: "h2" | "h3" }) {
  const [os] = useOs();
  return (
    <ol className="steps">
      {INSTALL_STEPS.map((step) => (
        <li key={step.title}>
          <div>
            <Heading className="step-title">{step.title}</Heading>
            <p>{step.detail}</p>
          </div>
          <CodeBlock lines={step.lines[os]} />
        </li>
      ))}
    </ol>
  );
}

export function ActivateBlock() {
  const [os] = useOs();
  return <CodeBlock lines={["cd indexa", activateLine[os]]} title="In a new terminal" />;
}

export function UpdateBlock() {
  const [os] = useOs();
  return (
    <CodeBlock
      title="From the indexa folder"
      lines={["git pull", activateLine[os], "pip install -e .", "cd apps/web", "npm install", "npm run build", "cd ../.."]}
    />
  );
}
