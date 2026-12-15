import { describe, expect, it } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./table";

function renderSampleTable(count: number, props?: { paginate?: boolean; sortable?: boolean; defaultPageSize?: number }) {
  const rows = Array.from({ length: count }, (_, idx) => ({
    id: `row-${idx + 1}`,
    label: `Registro ${idx + 1}`,
    score: (count - idx) * 10,
  }));

  return render(
    <Table {...props}>
      <TableHeader>
        <TableRow>
          <TableHead>ID</TableHead>
          <TableHead>Nome</TableHead>
          <TableHead>Pontos</TableHead>
          <TableHead>Ações</TableHead>
          <TableHead />
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.id}>
            <TableCell>{row.id}</TableCell>
            <TableCell>{row.label}</TableCell>
            <TableCell>{row.score}</TableCell>
            <TableCell>
              <button type="button">Editar</button>
            </TableCell>
            <TableCell>
              <button type="button">Excluir</button>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

describe("Table built-in pagination and sorting", () => {
  it("paginates rows with default page size 20 and navigates across pages", () => {
    renderSampleTable(45);

    expect(screen.getByText("Exibindo 1–20 de 45 registros")).toBeInTheDocument();
    expect(screen.getByText("1 / 3")).toBeInTheDocument();
    expect(screen.getByText("Registro 1")).toBeInTheDocument();
    expect(screen.getByText("Registro 20")).toBeInTheDocument();
    expect(screen.queryByText("Registro 21")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Próxima página" }));
    expect(screen.getByText("Exibindo 21–40 de 45 registros")).toBeInTheDocument();
    expect(screen.getByText("2 / 3")).toBeInTheDocument();
    expect(screen.getByText("Registro 21")).toBeInTheDocument();
    expect(screen.queryByText("Registro 20")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Última página" }));
    expect(screen.getByText("Exibindo 41–45 de 45 registros")).toBeInTheDocument();
    expect(screen.getByText("3 / 3")).toBeInTheDocument();
    expect(screen.getByText("Registro 45")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Primeira página" }));
    expect(screen.getByText("Exibindo 1–20 de 45 registros")).toBeInTheDocument();
  });

  it("changes page size and resets to page 1", () => {
    renderSampleTable(25);

    fireEvent.click(screen.getByRole("button", { name: "Próxima página" }));
    expect(screen.getByText("2 / 2")).toBeInTheDocument();

    const select = screen.getByLabelText("Linhas por página");
    fireEvent.change(select, { target: { value: "10" } });

    expect(screen.getByText("Exibindo 1–10 de 25 registros")).toBeInTheDocument();
    expect(screen.getByText("1 / 3")).toBeInTheDocument();
    expect(screen.getByText("Registro 10")).toBeInTheDocument();
    expect(screen.queryByText("Registro 11")).not.toBeInTheDocument();
  });

  it("omits pagination footer when paginate={false}", () => {
    renderSampleTable(25, { paginate: false });

    expect(screen.queryByText(/Exibindo/)).not.toBeInTheDocument();
    expect(screen.getByText("Registro 1")).toBeInTheDocument();
    expect(screen.getByText("Registro 25")).toBeInTheDocument();
  });

  it("does not paginate single empty-state colSpan placeholder row", () => {
    render(
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>A</TableHead>
            <TableHead>B</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow>
            <TableCell colSpan={2}>Nenhum item encontrado</TableCell>
          </TableRow>
        </TableBody>
      </Table>
    );

    expect(screen.getByText("Nenhum item encontrado")).toBeInTheDocument();
    expect(screen.queryByText(/Exibindo/)).not.toBeInTheDocument();
  });

  it("sorts data columns asc -> desc -> reset and skips control columns", () => {
    renderSampleTable(3);

    const pointsHeader = screen.getByRole("columnheader", { name: "Pontos" });
    expect(pointsHeader).toHaveAttribute("aria-sort", "none");

    // Control columns ("Ações" and empty header) must NOT be sortable
    const actionsHeader = screen.getByText("Ações").closest("th");
    expect(actionsHeader).not.toHaveAttribute("aria-sort");
    expect(actionsHeader).not.toHaveAttribute("data-sortable", "true");

    // Ascending numeric sort: 10, 20, 30
    fireEvent.click(pointsHeader);
    expect(pointsHeader).toHaveAttribute("aria-sort", "ascending");
    const tbody = screen.getAllByRole("rowgroup")[1];
    let bodyRows = within(tbody).getAllByRole("row");
    expect(bodyRows[0]).toHaveTextContent("Registro 3");
    expect(bodyRows[2]).toHaveTextContent("Registro 1");

    // Descending numeric sort: 30, 20, 10
    fireEvent.click(pointsHeader);
    expect(pointsHeader).toHaveAttribute("aria-sort", "descending");
    bodyRows = within(tbody).getAllByRole("row");
    expect(bodyRows[0]).toHaveTextContent("Registro 1");
    expect(bodyRows[2]).toHaveTextContent("Registro 3");

    // Third click resets sorting
    fireEvent.click(pointsHeader);
    expect(pointsHeader).toHaveAttribute("aria-sort", "none");
  });

  it("skips columns explicitly marked data-sortable='false' or containing checkbox controls", () => {
    render(
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>
              <input type="checkbox" aria-label="Selecionar todos" />
            </TableHead>
            <TableHead data-sortable="false">Fixo</TableHead>
            <TableHead>Nome</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow>
            <TableCell><input type="checkbox" /></TableCell>
            <TableCell>1</TableCell>
            <TableCell>Beta</TableCell>
          </TableRow>
          <TableRow>
            <TableCell><input type="checkbox" /></TableCell>
            <TableCell>2</TableCell>
            <TableCell>Alfa</TableCell>
          </TableRow>
        </TableBody>
      </Table>
    );

    const checkboxHeader = screen.getByLabelText("Selecionar todos").closest("th");
    expect(checkboxHeader).not.toHaveAttribute("aria-sort");

    const fixedHeader = screen.getByText("Fixo").closest("th");
    expect(fixedHeader).not.toHaveAttribute("aria-sort");

    const nameHeader = screen.getByRole("columnheader", { name: "Nome" });
    fireEvent.click(nameHeader);
    const tbody = screen.getAllByRole("rowgroup")[1];
    const bodyRows = within(tbody).getAllByRole("row");
    expect(bodyRows[0]).toHaveTextContent("Alfa");
    expect(bodyRows[1]).toHaveTextContent("Beta");
  });
});
