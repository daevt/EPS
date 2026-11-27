import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider, createBrowserRouter } from "react-router-dom";
import { createQueryClient, keys } from "./api/queryClient";
import "./index.css";
import { routes } from "./router";

const router = createBrowserRouter(routes);

// A 401 on any request means the session ended: forget the user, so the route guards send
// them to /login (the backend is the only source of truth for the session).
const queryClient = createQueryClient(() => {
  queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
  queryClient.setQueryData(keys.me, null);
});

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </StrictMode>,
  );
}
