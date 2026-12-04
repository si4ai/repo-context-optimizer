import { open } from "./store";
test("get", () => { open().get("k"); });
