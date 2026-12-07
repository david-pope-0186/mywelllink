// The shared table from the screenshots: sortable columns, a search box, a Columns
// picker and rows per page. Used by Policy Watch, Events, Reports and the admin pages.
import {
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
  type VisibilityState,
} from "@tanstack/react-table";
import { useId, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { cx } from "./ui";

interface Props<T> {
  data: T[];
  columns: ColumnDef<T, unknown>[];
  caption: string;
  searchPlaceholder?: string;
  initialSort?: SortingState;
  initialHidden?: string[];
  pageSizes?: number[];
  empty?: ReactNode;
  toolbar?: ReactNode;
  renderExpanded?: (row: T) => ReactNode;
}

export function DataTable<T>({
  data,
  columns,
  caption,
  searchPlaceholder = "Search this table",
  initialSort = [],
  initialHidden = [],
  pageSizes = [10, 25, 50],
  empty = "Nothing to show.",
  toolbar,
  renderExpanded,
}: Props<T>) {
  const [sorting, setSorting] = useState<SortingState>(initialSort);
  const [filter, setFilter] = useState("");
  const [visibility, setVisibility] = useState<VisibilityState>(Object.fromEntries(initialHidden.map((c) => [c, false])));
  const [expanded, setExpanded] = useState<string | null>(null);
  const [showCols, setShowCols] = useState(false);
  const searchId = useId();
  const colsId = useId();

  const table = useReactTable({
    data,
    columns,
    state: { sorting, globalFilter: filter, columnVisibility: visibility },
    onSortingChange: setSorting,
    onGlobalFilterChange: setFilter,
    onColumnVisibilityChange: setVisibility,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize: pageSizes[0] } },
  });

  const rows = table.getRowModel().rows;
  const { pageIndex, pageSize } = table.getState().pagination;
  const total = table.getFilteredRowModel().rows.length;
  const nCols = table.getVisibleLeafColumns().length;

  return (
    <div className="rounded-xl border border-line bg-surface">
      <div className="flex flex-wrap items-center gap-3 border-b border-line p-3">
        <label htmlFor={searchId} className="sr-only">
          {searchPlaceholder}
        </label>
        <input
          id={searchId}
          type="search"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder={searchPlaceholder}
          className="min-h-10 w-full max-w-xs rounded-lg border border-line bg-page px-3"
        />
        {toolbar}
        <div className="relative ml-auto">
          <button
            type="button"
            aria-expanded={showCols}
            aria-controls={colsId}
            onClick={() => setShowCols((v) => !v)}
            className="min-h-10 rounded-lg border border-line px-3 text-sm font-medium hover:bg-panel"
          >
            Columns
          </button>
          {showCols && (
            <fieldset id={colsId} className="absolute right-0 z-20 mt-2 w-56 rounded-xl border border-line bg-surface p-3 shadow-lg">
              <legend className="sr-only">Columns to show</legend>
              {table
                .getAllLeafColumns()
                .filter((c) => c.getCanHide())
                .map((c) => (
                  <label key={c.id} className="flex min-h-9 items-center gap-2 text-sm">
                    <input type="checkbox" checked={c.getIsVisible()} onChange={c.getToggleVisibilityHandler()} />
                    {typeof c.columnDef.header === "string" ? c.columnDef.header : c.id}
                  </label>
                ))}
            </fieldset>
          )}
        </div>
      </div>

      {/* relative: keeps screen-reader-only text inside the scroll box (else it widens the page on phones) */}
      <div className="relative overflow-x-auto">
        <table className="w-full border-collapse text-left">
          <caption className="sr-only">{caption}</caption>
          <thead>
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id} className="border-b border-line bg-panel">
                {hg.headers.map((h) => {
                  const sorted = h.column.getIsSorted();
                  return (
                    <th
                      key={h.id}
                      scope="col"
                      aria-sort={sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : undefined}
                      className="whitespace-nowrap px-4 py-3 text-sm font-semibold"
                    >
                      {h.column.getCanSort() ? (
                        <button type="button" onClick={h.column.getToggleSortingHandler()} className="inline-flex items-center gap-1 hover:text-accent">
                          {flexRender(h.column.columnDef.header, h.getContext())}
                          <span aria-hidden="true" className="text-ink-faint">
                            {sorted === "asc" ? "↑" : sorted === "desc" ? "↓" : "↕"}
                          </span>
                        </button>
                      ) : (
                        flexRender(h.column.columnDef.header, h.getContext())
                      )}
                    </th>
                  );
                })}
                {renderExpanded && <th scope="col" className="px-4 py-3"><span className="sr-only">Details</span></th>}
              </tr>
            ))}
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <td colSpan={nCols + (renderExpanded ? 1 : 0)} className="px-4 py-8 text-center text-ink-soft">
                  {empty}
                </td>
              </tr>
            )}
            {rows.map((row) => (
              <FragmentRow key={row.id}>
                <tr className="border-b border-line align-top hover:bg-page">
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="px-4 py-3">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                  {renderExpanded && (
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        aria-expanded={expanded === row.id}
                        onClick={() => setExpanded((e) => (e === row.id ? null : row.id))}
                        className="text-sm font-semibold text-accent hover:underline"
                      >
                        {expanded === row.id ? "Hide" : "Details"}
                        <span className="sr-only"> for row {row.index + 1}</span>
                      </button>
                    </td>
                  )}
                </tr>
                {renderExpanded && expanded === row.id && (
                  <tr className="border-b border-line bg-page">
                    <td colSpan={nCols + 1} className="px-4 py-4">
                      {renderExpanded(row.original)}
                    </td>
                  </tr>
                )}
              </FragmentRow>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 p-3 text-sm">
        <label className="flex items-center gap-2">
          Rows per page
          <select
            value={pageSize}
            onChange={(e) => table.setPageSize(Number(e.target.value))}
            className="min-h-9 rounded-lg border border-line bg-surface px-2"
          >
            {pageSizes.map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>
        <span className="text-ink-soft" aria-live="polite">
          {total === 0 ? "0 rows" : `${pageIndex * pageSize + 1}–${Math.min(total, (pageIndex + 1) * pageSize)} of ${total}`}
        </span>
        <div className="flex gap-2">
          <PagerButton onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()}>
            Previous
          </PagerButton>
          <PagerButton onClick={() => table.nextPage()} disabled={!table.getCanNextPage()}>
            Next
          </PagerButton>
        </div>
      </div>
    </div>
  );
}

function FragmentRow({ children }: { children: ReactNode }) {
  return <>{children}</>;
}

function PagerButton({ children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" className={cx("min-h-9 rounded-lg border border-line px-3 font-medium hover:bg-panel disabled:opacity-50")} {...rest}>
      {children}
    </button>
  );
}
