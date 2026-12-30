import { useEffect } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { PrintsProvider } from "./api/usePrints";
import { Approve, Enroll } from "./pages/Approve";
import { Filaments } from "./pages/Filaments";
import { Home } from "./pages/Home";
import { PrintDetail } from "./pages/PrintDetail";
import { Workshop } from "./pages/Workshop";

function App() {
  const { pathname, hash } = useLocation();
  useEffect(() => {
    const target = hash && document.getElementById(hash.slice(1));
    if (target) target.scrollIntoView();
    else window.scrollTo(0, 0);
  }, [pathname, hash]);

  return (
    <PrintsProvider>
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
          <Route path="/ok" element={<Enroll />} />
          <Route path="/ok/:id" element={<Approve />} />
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
