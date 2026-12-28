const PATHS = {
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4 21a8 8 0 0 1 16 0",
  queue: "M4 6h16M4 12h16M4 18h10",
  shield: "M12 3 5 6v5c0 4.5 3 8 7 10 4-2 7-5.500 7-10V6Zm-3 9 2 2 4-4",
  route: "M6 4v6a4 4 0 0 0 4 4h8m-3-3 3 3-3 3M6 20v-4",
  bolt: "M13 3 5 14h6l-1 7 9-12h-6Z",
  spark: "M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2ZM19 17v4M17 19h4",
  box: "m12 3 8 4v10l-8 4-8-4V7Zm-8 4 8 4 8-4m-8 4v10",
  book: "M12 6C9 4 6 4 4 5v14c2-1 5-1 8 1 3-2 6-2 8-1V5c-2-1-5-1-8 1Zm0 0v14",
  ticket: "M4 7h16v3a2 2 0 0 0 0 4v3H4v-3a2 2 0 0 0 0-4Zm10 0v10",
  truck: "M3 6h11v10H3Zm11 4h4l3 3v3h-7M7 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm10 0a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z",
  coins: "M9 11c3.300 0 6-1.300 6-3s-2.700-3-6-3-6 1.300-6 3 2.700 3 6 3ZM3 8v4c0 1.700 2.700 3 6 3m12-2c0 1.700-2.700 3-6 3s-6-1.300-6-3 2.700-3 6-3 6 1.300 6 3Zm-12 0v4c0 1.700 2.700 3 6 3s6-1.300 6-3v-4",
  check: "M9 12l2 2 4-5M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z",
  card: "M3 6h18v12H3Zm0 4h18M7 15h4",
  send: "M4 12 20 4l-6 16-3-7Z",
  chat: "M4 5h16v11H9l-5 4Z",
};

export default function Icon({ name, ...props }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>
      <path d={PATHS[name]} />
    </svg>
  );
}
