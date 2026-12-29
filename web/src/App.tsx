import { useEffect } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { PrintsProvider } from "./api/usePrints";
import { Tints } from "./components/Model";
import { Filaments } from "./pages/Filaments";
import { Home } from "./pages/Home";
import { PrintDetail } from "./pages/PrintDetail";
import { Workshop } from "./pages/Workshop";

function App() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0); // newer Chrome returns a promise here, which must not reach React
  }, [pathname]);

  return (
    <PrintsProvider>
      <Tints />
      <header>
        <NavLink to="/" className="brand">Vitor Soller 3D</NavLink>
        <nav>
          <NavLink to="/" end>Peças</NavLink>
          <NavLink to="/filamentos">Filamentos</NavLink>
          <NavLink to="/impressora">Impressora</NavLink>
        </nav>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/filamentos" element={<Filaments />} />
          <Route path="/impressora" element={<Workshop />} />
          <Route path="/impressoes/:id" element={<PrintDetail />} />
        </Routes>
      </main>
      <footer>
        <a href="https://vsoller.com.br">vsoller.com.br</a>
      </footer>
    </PrintsProvider>
  );
}

export default App;
