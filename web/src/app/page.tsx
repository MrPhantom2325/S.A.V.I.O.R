import Story from "@/components/Story";
import IntroGate from "@/intro/IntroGate";

// the intro (loader -> start page -> Enter) in front of the story, which loads underneath
export default function Page() {
  return (
    <IntroGate>
      <Story />
    </IntroGate>
  );
}
