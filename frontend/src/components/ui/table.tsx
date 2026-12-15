import * as React from "react";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  DEFAULT_TABLE_PAGE_SIZE,
  Pager,
  TABLE_PAGE_SIZE_OPTIONS,
} from "@/components/ui/pager";

export type SortDirection = "asc" | "desc";

interface TableContextValue {
  paginate: boolean;
  page: number;
  pageSize: number;
  reportTotalRows: (count: number) => void;
  sortable: boolean;
  sortCol: number | null;
  sortDir: SortDirection | null;
  toggleSort: (colIndex: number) => void;
}

const TableContext = React.createContext<TableContextValue | null>(null);

const CONTROL_COLUMN_LABELS = new Set([
  "",
  "#",
  "ação",
  "ações",
  "acao",
  "acoes",
  "action",
  "actions",
  "ativa",
  "ativo",
  "selecionar",
  "select",
  "controle",
  "controles",
  "control",
  "controls",
]);

function extractText(node: React.ReactNode): string {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(extractText).join(" ");
  if (React.isValidElement<{ children?: React.ReactNode }>(node)) {
    return extractText(node.props.children);
  }
  return "";
}

function hasInteractiveChild(node: React.ReactNode): boolean {
  if (node == null || typeof node !== "object") return false;
  if (Array.isArray(node)) return node.some(hasInteractiveChild);
  if (React.isValidElement<{ children?: React.ReactNode; type?: unknown }>(node)) {
    if (
      node.type === "button" ||
      node.type === "input" ||
      node.type === "select" ||
      node.type === "a"
    ) {
      return true;
    }
    return hasInteractiveChild(node.props.children);
  }
  return false;
}

function isControlHeaderCell(cell: React.ReactElement<Record<string, unknown>>): boolean {
  const props = cell.props;
  if (props["data-sortable"] === "false" || props["data-sortable"] === false) {
    return true;
  }
  if (typeof props.onClick === "function") {
    return true;
  }
  if (hasInteractiveChild(props.children as React.ReactNode)) {
    return true;
  }
  const label = extractText(props.children as React.ReactNode).trim().toLowerCase();
  return CONTROL_COLUMN_LABELS.has(label);
}

function parseComparableDate(text: string): number | null {
  // DD/MM/YYYY or DD/MM/YYYY, HH:MM(:SS)
  const brMatch = text.match(/^(\d{2})\/(\d{2})\/(\d{4})(?:[,\s]+(\d{2}):(\d{2})(?::(\d{2}))?)?$/);
  if (brMatch) {
    const [, d, m, y, hh = "0", mm = "0", ss = "0"] = brMatch;
    const ts = Date.UTC(Number(y), Number(m) - 1, Number(d), Number(hh), Number(mm), Number(ss));
    return Number.isNaN(ts) ? null : ts;
  }
  // ISO YYYY-MM-DD...
  if (/^\d{4}-\d{2}-\d{2}/.test(text)) {
    const ts = Date.parse(text);
    return Number.isNaN(ts) ? null : ts;
  }
  return null;
}

function parseComparableNumber(text: string): number | null {
  const cleaned = text.replace(/\s+/g, "");
  if (!cleaned) return null;
  // Pure integer/decimal (dot or PT-BR thousand-dot + comma-decimal)
  if (/^-?\d{1,3}(\.\d{3})+(,\d+)?%?$/.test(cleaned)) {
    const normalized = cleaned.replace(/%$/, "").replace(/\./g, "").replace(",", ".");
    const num = Number(normalized);
    return Number.isFinite(num) ? num : null;
  }
  if (/^-?\d+(,\d+)?%?$/.test(cleaned)) {
    const normalized = cleaned.replace(/%$/, "").replace(",", ".");
    const num = Number(normalized);
    return Number.isFinite(num) ? num : null;
  }
  if (/^-?\d+(\.\d+)?%?$/.test(cleaned)) {
    const num = Number(cleaned.replace(/%$/, ""));
    return Number.isFinite(num) ? num : null;
  }
  return null;
}

function isEmptySortValue(text: string): boolean {
  const t = text.trim().toLowerCase();
  return t === "" || t === "—" || t === "-" || t === "null" || t === "n/a";
}

function compareCellValues(aRaw: string, bRaw: string, dir: SortDirection): number {
  const aEmpty = isEmptySortValue(aRaw);
  const bEmpty = isEmptySortValue(bRaw);
  if (aEmpty && bEmpty) return 0;
  if (aEmpty) return 1; // Always push empty/placeholder values to the bottom
  if (bEmpty) return -1;

  const a = aRaw.trim();
  const b = bRaw.trim();
  const factor = dir === "asc" ? 1 : -1;

  const aDate = parseComparableDate(a);
  const bDate = parseComparableDate(b);
  if (aDate !== null && bDate !== null) {
    return (aDate - bDate) * factor;
  }

  const aNum = parseComparableNumber(a);
  const bNum = parseComparableNumber(b);
  if (aNum !== null && bNum !== null) {
    return (aNum - bNum) * factor;
  }

  return a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" }) * factor;
}

function getRowCellText(row: React.ReactNode, colIndex: number): string {
  if (!React.isValidElement<{ children?: React.ReactNode }>(row)) return "";
  const cells = React.Children.toArray(row.props.children).filter((child) =>
    React.isValidElement(child)
  );
  const cell = cells[colIndex];
  if (!cell) return "";
  return extractText(cell);
}

function isEmptyPlaceholderRow(node: React.ReactNode): boolean {
  if (!React.isValidElement<{ children?: React.ReactNode }>(node)) {
    return false;
  }
  const cells = React.Children.toArray(node.props.children).filter((child) =>
    React.isValidElement(child)
  );
  if (cells.length !== 1) return false;
  const onlyCell = cells[0];
  if (!React.isValidElement<{ colSpan?: number }>(onlyCell)) return false;
  return (onlyCell.props.colSpan ?? 1) > 1;
}

export interface TableProps extends React.HTMLAttributes<HTMLTableElement> {
  /** Enables built-in client-side pagination (default: true). Pass false for server-paginated or fixed-matrix tables. */
  paginate?: boolean;
  /** Enables built-in client-side column sorting on non-control header cells (default: true). */
  sortable?: boolean;
  defaultPageSize?: number;
  pageSizeOptions?: readonly number[];
  wrapperClassName?: string;
}

const TableHeader = React.forwardRef<HTMLTableSectionElement, React.HTMLAttributes<HTMLTableSectionElement>>(
  ({ className, ...props }, ref) => (
    <thead ref={ref} className={cn("[&_tr]:border-b", className)} {...props} />
  )
);
TableHeader.displayName = "TableHeader";

const TableRow = React.forwardRef<HTMLTableRowElement, React.HTMLAttributes<HTMLTableRowElement>>(
  ({ className, ...props }, ref) => (
    <tr
      ref={ref}
      className={cn("border-b border-border transition-colors hover:bg-muted/50", className)}
      {...props}
    />
  )
);
TableRow.displayName = "TableRow";

const TableHead = React.forwardRef<HTMLTableCellElement, React.ThHTMLAttributes<HTMLTableCellElement>>(
  ({ className, ...props }, ref) => (
    <th
      ref={ref}
      className={cn(
        "h-10 px-4 text-left align-middle text-xs font-medium uppercase tracking-wide text-muted-foreground",
        className
      )}
      {...props}
    />
  )
);
TableHead.displayName = "TableHead";

function enhanceHeaderRow(
  row: React.ReactElement<{ children?: React.ReactNode }>,
  sortCol: number | null,
  sortDir: SortDirection | null,
  toggleSort: (colIndex: number) => void
): React.ReactElement {
  let colIndex = 0;
  const nextCells = React.Children.map(row.props.children, (child) => {
    if (!React.isValidElement<Record<string, unknown>>(child)) {
      return child;
    }
    const isHeaderCell = child.type === "th" || child.type === TableHead;
    const currentIndex = colIndex;
    colIndex += Number(child.props.colSpan ?? 1);

    if (!isHeaderCell || isControlHeaderCell(child)) {
      return child;
    }

    const isActive = sortCol === currentIndex && sortDir !== null;
    const existingClassName = typeof child.props.className === "string" ? child.props.className : "";
    const isRightAligned = existingClassName.includes("text-right");
    const isCenterAligned = existingClassName.includes("text-center");

    const sortIcon = isActive ? (
      sortDir === "asc" ? (
        <ArrowUp className="h-3 w-3 shrink-0 text-foreground" aria-hidden="true" />
      ) : (
        <ArrowDown className="h-3 w-3 shrink-0 text-foreground" aria-hidden="true" />
      )
    ) : (
      <ArrowUpDown className="h-3 w-3 shrink-0 opacity-35 transition-opacity group-hover/sort:opacity-80" aria-hidden="true" />
    );

    const headerLabel = extractText(child.props.children as React.ReactNode).trim();
    const ariaSort = isActive ? (sortDir === "asc" ? "ascending" : "descending") : "none";

    return React.cloneElement(child, {
      "aria-sort": ariaSort,
      "data-sortable": "true",
      tabIndex: 0,
      role: "columnheader",
      title: `Ordenar por ${headerLabel}`,
      onClick: () => toggleSort(currentIndex),
      onKeyDown: (e: React.KeyboardEvent) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          toggleSort(currentIndex);
        }
      },
      className: cn(
        existingClassName,
        "group/sort cursor-pointer select-none transition-colors hover:text-foreground"
      ),
      children: (
        <span
          className={cn(
            "inline-flex items-center gap-1",
            isRightAligned && "justify-end w-full",
            isCenterAligned && "justify-center w-full"
          )}
        >
          <span>{child.props.children as React.ReactNode}</span>
          {sortIcon}
        </span>
      ),
    });
  });

  return React.cloneElement(row, undefined, nextCells);
}

function enhanceTableHeaderChildren(
  children: React.ReactNode,
  sortCol: number | null,
  sortDir: SortDirection | null,
  toggleSort: (colIndex: number) => void
): React.ReactNode {
  return React.Children.map(children, (section) => {
    if (!React.isValidElement<{ children?: React.ReactNode }>(section)) {
      return section;
    }
    if (section.type !== "thead" && section.type !== TableHeader) {
      return section;
    }
    const rows = React.Children.map(section.props.children, (row) => {
      if (!React.isValidElement<{ children?: React.ReactNode }>(row)) {
        return row;
      }
      if (row.type !== "tr" && row.type !== TableRow) {
        return row;
      }
      return enhanceHeaderRow(row, sortCol, sortDir, toggleSort);
    });
    return React.cloneElement(section, undefined, rows);
  });
}

const Table = React.forwardRef<HTMLTableElement, TableProps>(
  (
    {
      className,
      wrapperClassName,
      paginate = true,
      sortable = true,
      defaultPageSize = DEFAULT_TABLE_PAGE_SIZE,
      pageSizeOptions = TABLE_PAGE_SIZE_OPTIONS,
      children,
      ...props
    },
    ref
  ) => {
    const [page, setPage] = React.useState(1);
    const [pageSize, setPageSize] = React.useState(defaultPageSize);
    const [totalRows, setTotalRows] = React.useState(0);
    const [sortCol, setSortCol] = React.useState<number | null>(null);
    const [sortDir, setSortDir] = React.useState<SortDirection | null>(null);

    const reportTotalRows = React.useCallback((count: number) => {
      setTotalRows((prev) => (prev === count ? prev : count));
    }, []);

    const toggleSort = React.useCallback((colIndex: number) => {
      setSortCol((prevCol) => {
        if (prevCol !== colIndex) {
          setSortDir("asc");
          setPage(1);
          return colIndex;
        }
        setSortDir((prevDir) => {
          if (prevDir === "asc") {
            setPage(1);
            return "desc";
          }
          setPage(1);
          return null;
        });
        return prevCol;
      });
    }, []);

    React.useEffect(() => {
      if (sortDir === null && sortCol !== null) {
        setSortCol(null);
      }
    }, [sortCol, sortDir]);

    React.useEffect(() => {
      const maxPage = Math.max(1, Math.ceil(totalRows / Math.max(1, pageSize)));
      if (page > maxPage) {
        setPage(maxPage);
      }
    }, [page, pageSize, totalRows]);

    const contextValue = React.useMemo<TableContextValue>(
      () => ({ paginate, page, pageSize, reportTotalRows, sortable, sortCol, sortDir, toggleSort }),
      [paginate, page, pageSize, reportTotalRows, sortable, sortCol, sortDir, toggleSort]
    );

    const enhancedChildren = sortable
      ? enhanceTableHeaderChildren(children, sortCol, sortDir, toggleSort)
      : children;

    return (
      <TableContext.Provider value={contextValue}>
        <div className={cn("w-full", wrapperClassName)}>
          <div className="relative w-full overflow-x-auto">
            <table ref={ref} className={cn("w-full caption-bottom text-sm", className)} {...props}>
              {enhancedChildren}
            </table>
          </div>
          {paginate && totalRows > 0 && (
            <Pager
              page={page}
              pageSize={pageSize}
              total={totalRows}
              pageSizeOptions={pageSizeOptions}
              onPageChange={setPage}
              onPageSizeChange={(nextSize) => {
                setPageSize(nextSize);
                setPage(1);
              }}
            />
          )}
        </div>
      </TableContext.Provider>
    );
  }
);
Table.displayName = "Table";

const TableBody = React.forwardRef<HTMLTableSectionElement, React.HTMLAttributes<HTMLTableSectionElement>>(
  ({ className, children, ...props }, ref) => {
    const ctx = React.useContext(TableContext);
    const allRows = React.Children.toArray(children);

    const isSinglePlaceholder = allRows.length === 1 && isEmptyPlaceholderRow(allRows[0]);
    const dataRowCount = isSinglePlaceholder ? 0 : allRows.length;

    const reportTotalRows = ctx?.reportTotalRows;
    React.useEffect(() => {
      if (ctx?.paginate && reportTotalRows) {
        reportTotalRows(dataRowCount);
      }
    }, [ctx?.paginate, dataRowCount, reportTotalRows]);

    let processedRows = allRows;
    if (ctx?.sortable && ctx.sortCol !== null && ctx.sortDir !== null && dataRowCount > 1) {
      const colIdx = ctx.sortCol;
      const dir = ctx.sortDir;
      processedRows = [...allRows].sort((a, b) =>
        compareCellValues(getRowCellText(a, colIdx), getRowCellText(b, colIdx), dir)
      );
    }

    let renderedChildren: React.ReactNode = processedRows;
    if (ctx?.paginate && dataRowCount > 0) {
      const safePageSize = Math.max(1, ctx.pageSize);
      const maxPage = Math.max(1, Math.ceil(dataRowCount / safePageSize));
      const safePage = Math.min(Math.max(1, ctx.page), maxPage);
      const start = (safePage - 1) * safePageSize;
      renderedChildren = processedRows.slice(start, start + safePageSize);
    }

    return (
      <tbody ref={ref} className={cn("[&_tr:last-child]:border-0", className)} {...props}>
        {renderedChildren}
      </tbody>
    );
  }
);
TableBody.displayName = "TableBody";

const TableCell = React.forwardRef<HTMLTableCellElement, React.TdHTMLAttributes<HTMLTableCellElement>>(
  ({ className, ...props }, ref) => (
    <td ref={ref} className={cn("p-4 align-middle", className)} {...props} />
  )
);
TableCell.displayName = "TableCell";

export { Table, TableHeader, TableBody, TableRow, TableHead, TableCell };
