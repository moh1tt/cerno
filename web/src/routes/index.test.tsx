// SPDX-License-Identifier: AGPL-3.0-or-later
import { render, screen } from "@testing-library/react";

import { HomePage } from "./index";

describe("HomePage", () => {
  it("renders the page heading and disclaimer", () => {
    render(<HomePage />);
    expect(screen.getByRole("heading", { name: "Cerno" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Home" })).toBeInTheDocument();
    expect(screen.getByText(/not investment advice/i)).toBeInTheDocument();
  });
});
