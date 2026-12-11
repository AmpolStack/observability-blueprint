export default function Home() {
  return (
    <main>
      <h1>lab next-web</h1>
      <p>
        Entry point of the polyglot lab chain: next-web -&gt; nest-api -&gt; python-api -&gt;
        dotnet-api.
      </p>
      <p>
        Traffic endpoint: <code>/api/orders?mode=ok|slow|fail</code>
      </p>
    </main>
  );
}
