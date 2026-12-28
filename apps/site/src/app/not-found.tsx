import Link from "next/link";

export default function NotFound() {
  return (
    <div className="wide page">
      <div className="page-head">
        <h1>There’s no page here</h1>
        <p>The address may have changed. Look for it in <Link href="/commands/">all commands</Link>, or press Ctrl K to search.</p>
      </div>
    </div>
  );
}
