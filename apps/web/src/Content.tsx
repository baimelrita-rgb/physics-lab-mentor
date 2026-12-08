import { InquiryGenerator } from "./workbench/InquiryGenerator";
import { TeacherHeader } from "./Teacher";

/** The content tab: new inquiry exercises from an archetype and a station (docs/23, stage 6). Exercises live in
 * content/flow/exercises; a generated one is a draft until it is approved. */
export function ContentTab() {
  return (
    <div className="t-page">
      <TeacherHeader tab="content" />
      <InquiryGenerator />
    </div>
  );
}
