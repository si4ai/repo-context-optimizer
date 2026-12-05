import express from "express";
const app = express();
/** List users. */
app.get("/users", (req, res) => { res.send("ok"); });
app.post("/users", handler);
app.delete("/users/:id", handler);
app.all("/health", handler);
