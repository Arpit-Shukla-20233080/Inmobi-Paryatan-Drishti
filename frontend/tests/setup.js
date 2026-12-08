import "@testing-library/jest-dom/vitest";
import { cleanup,configure } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(cleanup);
configure({asyncUtilTimeout:6000});
