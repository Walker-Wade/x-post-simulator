/**
 * Minimal Grok workflow example.
 * It does not post, pay, search the web, search X, or call an API.
 * The local reviewer is: python3 -m x_post_simulator review --adapter mock
 */
export default {
  name: "review-draft",
  description: "simulated review, not a traffic forecast",
  steps: [
    {
      name: "local-mock-review",
      command: "python3 -m x_post_simulator review --adapter mock",
      network: false,
      posts: false,
    },
  ],
};
