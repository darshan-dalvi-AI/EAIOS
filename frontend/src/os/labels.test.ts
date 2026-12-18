/* Words on screen that read as bugs.

   Seen on the live site: the setup wizard offered to "Add example it services
   documents", and the demo's chat greeted "Good afternoon, System" - the demo
   persona's name is the job title "System Administrator". */
import { describe, expect, it } from "vitest";

import { fieldLabel } from "./IndustryWizard";
import { greetName } from "../apps/ChatApp";

describe("field labels keep acronyms", () => {
  it("IT stays IT", () => expect(fieldLabel("IT Services & Consulting")).toBe("IT services"));
  it("ordinary words are lower-cased", () => {
    expect(fieldLabel("Manufacturing & Operations")).toBe("manufacturing");
    expect(fieldLabel("HR & Staffing")).toBe("HR");
    expect(fieldLabel("Something else")).toBe("something else");
  });
});

describe("greeting", () => {
  it("uses a real person's first name", () => expect(greetName("Asha Rao", false)).toBe(", Asha"));
  it("leaves the demo persona's job title out", () => expect(greetName("System Administrator", true)).toBe(""));
  it("copes with no name", () => expect(greetName(undefined, false)).toBe(""));
});
