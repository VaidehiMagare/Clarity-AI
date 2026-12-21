const api = (process.env.CLARITY_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

export default {
  devIndicators: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: api + "/:path*" }];
  },
};
