import Link from "next/link";

export default function NotFound() {
  return (
    <div className="space-y-4 py-12 text-center">
      <h1 className="text-3xl font-bold">Page not found</h1>
      <p className="text-neutral-600 dark:text-neutral-400">That page or tool doesn&apos;t exist, or it has moved.</p>
      <p className="space-x-4">
        <Link href="/" className="underline">
          Home
        </Link>
        <Link href="/tools" className="underline">
          All tools
        </Link>
      </p>
    </div>
  );
}
