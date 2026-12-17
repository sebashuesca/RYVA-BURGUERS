import { BrowserRouter, Route, Routes } from "react-router-dom";

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="*" element={<p>RYVA BURGERS</p>} />
      </Routes>
    </BrowserRouter>
  );
}
