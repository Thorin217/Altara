import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Navigate, RouterProvider } from "react-router-dom";
import { AuthProvider, RequireAuth } from "./components/auth";
import Layout from "./components/Layout";
import Bandeja from "./pages/Bandeja";
import Calidad from "./pages/Calidad";
import Cargas from "./pages/Cargas";
import Detalle from "./pages/Detalle";
import Login from "./pages/Login";
import Panel from "./pages/Panel";
import Plantilla from "./pages/Plantilla";
import ProductoFuentes from "./pages/ProductoFuentes";
import Productos from "./pages/Productos";
import ProveedorDetalle from "./pages/ProveedorDetalle";
import Proveedores from "./pages/Proveedores";
import Reglas from "./pages/Reglas";
import Taxonomia from "./pages/Taxonomia";
import "./styles/app.css";

const router = createBrowserRouter([
  { path: "/login", element: <Login /> },
  {
    path: "/",
    element: <RequireAuth><Layout /></RequireAuth>,
    children: [
      { index: true, element: <Panel />, handle: { title: "Panel" } },
      { path: "bandeja", element: <Bandeja />, handle: { title: "Bandeja de revisión" } },
      { path: "productos/:id", element: <Detalle />, handle: { title: "Detalle del producto" } },
      { path: "calidad", element: <Calidad />, handle: { title: "Calidad y costo" } },
      { path: "cargas", element: <Cargas />, handle: { title: "Cargas" } },
      { path: "proveedores", element: <Proveedores />, handle: { title: "Proveedores" } },
      { path: "proveedores/:id", element: <ProveedorDetalle />, handle: { title: "Proveedor" } },
      { path: "catalogo/productos", element: <Productos />, handle: { title: "Productos" } },
      { path: "catalogo/productos/:id", element: <ProductoFuentes />, handle: { title: "Fuentes del producto" } },
      { path: "catalogo/taxonomia", element: <Taxonomia />, handle: { title: "Taxonomía" } },
      { path: "catalogo/taxonomia/:id", element: <Plantilla />, handle: { title: "Plantilla de extracción" } },
      { path: "catalogo/reglas", element: <Reglas />, handle: { title: "Reglas de contenido" } },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthProvider>
      <RouterProvider router={router} />
    </AuthProvider>
  </StrictMode>,
);
