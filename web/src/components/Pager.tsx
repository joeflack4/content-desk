import { PAGE_SIZES } from '../logic/paging';

export function Pager({ page, pages, from, to, total, size, setPage, setSize }: {
  page: number; pages: number; from: number; to: number; total: number; size: number;
  setPage: (p: number) => void; setSize: (s: number) => void;
}) {
  return (
    <div className="pager">
      <span>{from}–{to} of {total}</span>
      <label>Per page
        <select value={size} onChange={(e) => { setSize(Number(e.target.value)); e.target.blur(); }}>
          {PAGE_SIZES.map((s) => <option key={s}>{s}</option>)}
        </select>
      </label>
      <span className="grow" />
      <button type="button" className="btn ghost" disabled={page <= 1} onClick={() => setPage(1)}>First</button>
      <button type="button" className="btn ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
      <span>Page {page} of {pages}</span>
      <button type="button" className="btn ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
      <button type="button" className="btn ghost" disabled={page >= pages} onClick={() => setPage(pages)}>Last</button>
    </div>
  );
}
