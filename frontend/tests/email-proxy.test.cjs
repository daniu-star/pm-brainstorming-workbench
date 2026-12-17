const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const Module = require("node:module");
const { EventEmitter } = require("node:events");
const ts = require("typescript");

const routePath = path.join(__dirname, "..", "app", "api", "email-proxy", "route.ts");
const source = fs.readFileSync(routePath, "utf-8");

const ENV_KEYS = [
  "EMAIL_PROXY_KEY",
  "SMTP_HOST",
  "SMTP_USERNAME",
  "SMTP_PASSWORD",
  "SMTP_PORT",
  "EMAIL_SMTP_ALLOWED_HOSTS",
];

const BASE_ENV = {
  EMAIL_PROXY_KEY: "test-proxy-key",
  SMTP_HOST: "smtp.163.com",
  SMTP_USERNAME: "sender@163.com",
  SMTP_PASSWORD: "auth-code",
  SMTP_PORT: "465",
};

/**
 * 以独立 Module 实例加载 route.ts：限流是模块级内存滑动窗口，每个用例都要有干净状态。
 * 只做 transpileModule（不落盘），不会触发 Next.js 运行时；测试里不发起真实 SMTP 连接。
 */
function loadRoute(transport) {
  const { outputText, diagnostics } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
      isolatedModules: true,
    },
    fileName: routePath,
    reportDiagnostics: true,
  });
  assert.equal((diagnostics || []).length, 0, "route.ts 转译不应有诊断");
  const originalLoad = Module._load;
  if (transport) {
    Module._load = function (request, parent, isMain) {
      if (
        (request === "node:tls" || request === "node:net") &&
        parent &&
        parent.filename === routePath
      ) {
        return { __esModule: true, default: { connect: transport.connect } };
      }
      return originalLoad.call(this, request, parent, isMain);
    };
  }
  try {
    const mod = new Module(routePath, module);
    mod.filename = routePath;
    mod.paths = Module._nodeModulePaths(path.dirname(routePath));
    mod._compile(outputText, routePath);
    return mod.exports;
  } finally {
    Module._load = originalLoad;
  }
}

function makeRequest({ body, headers = {} }) {
  const lower = new Map(
    Object.entries(headers).map(([key, value]) => [key.toLowerCase(), String(value)]),
  );
  return {
    headers: {
      get: (name) => {
        const key = String(name).toLowerCase();
        return lower.has(key) ? lower.get(key) : null;
      },
    },
    text: async () => (typeof body === "string" ? body : JSON.stringify(body)),
  };
}

async function withEnv(overrides, fn) {
  const saved = {};
  for (const key of ENV_KEYS) {
    saved[key] = process.env[key];
    delete process.env[key];
  }
  for (const [key, value] of Object.entries(overrides)) {
    if (value === undefined) delete process.env[key];
    else process.env[key] = String(value);
  }
  try {
    return await fn();
  } finally {
    for (const key of ENV_KEYS) {
      if (saved[key] === undefined) delete process.env[key];
      else process.env[key] = saved[key];
    }
  }
}

const GOOD_BODY = {
  to_email: "victim@example.com",
  subject: "验证码",
  text: "你的验证码是 123456",
  html: "<p>你的验证码是 123456</p>",
};

/** 假的 SMTP 传输：记录连接参数、AUTH 凭据、MAIL/RCPT 与完整 DATA 报文。 */
function createFakeTransport() {
  const state = { connects: [], user: null, password: null, mailFrom: null, rcptTo: null, data: [] };

  function makeSocket() {
    const socket = new EventEmitter();
    let authStage = 0;
    let awaitingData = false;
    let closed = false;
    socket.closed = false;
    socket.setEncoding = () => {};
    socket.destroy = () => {
      if (closed) return;
      closed = true;
      socket.closed = true;
      setImmediate(() => socket.emit("close"));
    };
    const reply = (text) => setImmediate(() => socket.emit("data", text));
    socket.write = (chunk) => {
      if (closed) return true;
      const text = Buffer.isBuffer(chunk) ? chunk.toString("utf-8") : String(chunk);
      if (awaitingData) {
        awaitingData = false;
        state.data.push(text);
        reply("250 2.0.0 queued\r\n");
        return true;
      }
      const line = text.replace(/\r\n$/, "");
      if (authStage === 1) {
        state.user = Buffer.from(line, "base64").toString("utf-8");
        authStage = 2;
        reply("334 UGFzc3dvcmQ6\r\n");
        return true;
      }
      if (authStage === 2) {
        state.password = Buffer.from(line, "base64").toString("utf-8");
        authStage = 0;
        reply("235 2.7.0 Authentication successful\r\n");
        return true;
      }
      if (line.startsWith("EHLO ")) {
        reply("250-fake.example\r\n250 AUTH LOGIN\r\n");
      } else if (line === "AUTH LOGIN") {
        authStage = 1;
        reply("334 VXNlcm5hbWU6\r\n");
      } else if (line.startsWith("MAIL FROM:")) {
        state.mailFrom = line.slice("MAIL FROM:".length);
        reply("250 2.1.0 OK\r\n");
      } else if (line.startsWith("RCPT TO:")) {
        state.rcptTo = line.slice("RCPT TO:".length);
        reply("250 2.1.5 OK\r\n");
      } else if (line === "DATA") {
        awaitingData = true;
        reply("354 End data with <CR><LF>.<CR><LF>\r\n");
      } else if (line === "QUIT") {
        reply("221 2.0.0 Bye\r\n");
      }
      return true;
    };
    setImmediate(() => socket.emit("data", "220 fake ESMTP ready\r\n"));
    return socket;
  }

  return {
    state,
    connect: (options) => {
      state.connects.push(options);
      return makeSocket();
    },
  };
}

function decodeRfc2047(value) {
  return value.replace(/=\?UTF-8\?B\?([^?]+)\?=/gi, (_all, b64) =>
    Buffer.from(b64, "base64").toString("utf-8"),
  );
}

test("安全不变量：默认白名单/端口/限流/body 上限/常量时间比较", () => {
  assert.match(source, /DEFAULT_ALLOWED_SMTP_HOSTS = \["smtp\.qq\.com", "smtp\.163\.com", "smtp\.exmail\.qq\.com"\]/);
  assert.match(source, /ALLOWED_SMTP_PORTS = new Set\(\[25, 465, 587\]\)/);
  assert.match(source, /MAX_BODY_BYTES = 64 \* 1024/);
  assert.match(source, /RATE_LIMIT_PER_IP = 10/);
  assert.match(source, /RATE_LIMIT_GLOBAL = 60/);
  assert.match(source, /timingSafeEqual/);
  // Round156：代理侧凭据优先；只有完全未配置时才走受控回退（白名单主机 + 465）。
  assert.match(source, /resolveSmtpCredentials/);
  assert.match(source, /受控回退/);
  assert.match(source, /EMAIL_SMTP_ALLOWED_HOSTS/);
});

test("未配置 EMAIL_PROXY_KEY 时 fail-closed 返回 500", async () => {
  const route = loadRoute();
  const resp = await withEnv({}, () =>
    route.POST(makeRequest({ body: GOOD_BODY, headers: { "x-api-key": "anything" } })),
  );
  assert.equal(resp.status, 500);
  const body = await resp.json();
  assert.match(body.error, /EMAIL_PROXY_KEY/);
});

test("缺少/错误 x-api-key 返回 401；正确 key 才进入业务校验", async () => {
  const route = loadRoute();
  await withEnv(BASE_ENV, async () => {
    const missing = await route.POST(makeRequest({ body: GOOD_BODY }));
    assert.equal(missing.status, 401);
    const wrong = await route.POST(
      makeRequest({ body: GOOD_BODY, headers: { "x-api-key": "wrong-key", "x-forwarded-for": "198.51.100.1" } }),
    );
    assert.equal(wrong.status, 401);
    const ok = await route.POST(
      makeRequest({
        body: { ...GOOD_BODY, to_email: "not-an-email" },
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.2" },
      }),
    );
    assert.equal(ok.status, 400);
    const body = await ok.json();
    assert.match(body.error, /invalid to_email/);
  });
});

test("代理侧未配置 SMTP 凭据时，受控回退请求体凭据（白名单主机 + 465）", async () => {
  const transport = createFakeTransport();
  const route = loadRoute(transport);
  // 生产现状：Vercel 只配 EMAIL_PROXY_KEY，SMTP 凭据在 HF Space，由后端随请求体带来。
  // Round155 曾改为直接 503，导致验证码全量发不出（Round156 恢复受控回退）。
  const body = {
    ...GOOD_BODY,
    smtp_host: "smtp.163.com",
    smtp_port: 465,
    smtp_user: "sender@163.com",
    smtp_password: "auth-code-from-space",
  };
  await withEnv({ EMAIL_PROXY_KEY: "test-proxy-key" }, async () => {
    const resp = await route.POST(
      makeRequest({ body, headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.3" } }),
    );
    assert.equal(resp.status, 200);
    const json = await resp.json();
    assert.equal(json.success, true);
    assert.equal(JSON.stringify(json).includes("auth-code-from-space"), false, "响应不得回显 SMTP 密码");
  });
  assert.equal(transport.state.connects.length, 1);
  assert.equal(transport.state.connects[0].host, "smtp.163.com");
  assert.equal(transport.state.connects[0].port, 465);
  assert.equal(transport.state.user, "sender@163.com");
  assert.equal(transport.state.password, "auth-code-from-space");
});

test("回退路径仍受白名单/端口/字段校验约束，非法请求不会发起 SMTP 连接", async () => {
  const cases = [
    { label: "缺凭据", body: { ...GOOD_BODY }, status: 400, pattern: /缺少 smtp_host\/smtp_user\/smtp_password/ },
    {
      label: "主机不在白名单",
      body: { ...GOOD_BODY, smtp_host: "evil.example.com", smtp_user: "u@163.com", smtp_password: "x" },
      status: 400,
      pattern: /不在允许的主机白名单内/,
    },
    {
      label: "端口不是 465",
      body: { ...GOOD_BODY, smtp_host: "smtp.163.com", smtp_port: 587, smtp_user: "u@163.com", smtp_password: "x" },
      status: 400,
      pattern: /不支持的 SMTP 端口/,
    },
    {
      label: "端口非法",
      body: { ...GOOD_BODY, smtp_host: "smtp.163.com", smtp_port: 2525, smtp_user: "u@163.com", smtp_password: "x" },
      status: 400,
      pattern: /端口白名单/,
    },
    {
      label: "用户含 CRLF",
      body: { ...GOOD_BODY, smtp_host: "smtp.163.com", smtp_user: "u@163.com\r\nBcc: x@y.com", smtp_password: "x" },
      status: 400,
      pattern: /smtp_user 配置非法/,
    },
  ];
  for (const [index, item] of cases.entries()) {
    const transport = createFakeTransport();
    const route = loadRoute(transport);
    await withEnv({ EMAIL_PROXY_KEY: "test-proxy-key" }, async () => {
      const resp = await route.POST(
        makeRequest({
          body: item.body,
          headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": `198.51.100.${20 + index}` },
        }),
      );
      assert.equal(resp.status, item.status, item.label);
      assert.match((await resp.json()).error, item.pattern, item.label);
    });
    assert.equal(transport.state.connects.length, 0, `${item.label} 时不得发起 SMTP 连接`);
  }
});

test("代理侧已配置凭据时请求体 smtp_* 不生效（环境变量优先）", async () => {
  const transport = createFakeTransport();
  const route = loadRoute(transport);
  await withEnv(BASE_ENV, async () => {
    const resp = await route.POST(
      makeRequest({
        body: { ...GOOD_BODY, smtp_host: "smtp.qq.com", smtp_user: "attacker@qq.com", smtp_password: "attacker" },
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.40" },
      }),
    );
    assert.equal(resp.status, 200);
  });
  assert.equal(transport.state.connects[0].host, "smtp.163.com");
  assert.equal(transport.state.user, "sender@163.com");
  assert.equal(transport.state.password, "auth-code");
});

test("代理侧凭据不完整（只配了一部分）时返回 503，不静默回退请求体", async () => {
  const transport = createFakeTransport();
  const route = loadRoute(transport);
  await withEnv({ EMAIL_PROXY_KEY: "test-proxy-key", SMTP_HOST: "smtp.163.com" }, async () => {
    const resp = await route.POST(
      makeRequest({
        body: { ...GOOD_BODY, smtp_host: "smtp.163.com", smtp_user: "u@163.com", smtp_password: "x" },
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.41" },
      }),
    );
    assert.equal(resp.status, 503);
    assert.match((await resp.json()).error, /配置不完整/);
  });
  assert.equal(transport.state.connects.length, 0);
});

test("SMTP_HOST 白名单：请求体 host 不能绕过；EMAIL_SMTP_ALLOWED_HOSTS 可覆盖", async () => {
  const route = loadRoute();
  await withEnv({ ...BASE_ENV, SMTP_HOST: "evil.example.com" }, async () => {
    const resp = await route.POST(
      makeRequest({
        body: { ...GOOD_BODY, smtp_host: "smtp.163.com" },
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.4" },
      }),
    );
    assert.equal(resp.status, 503);
    const json = await resp.json();
    assert.match(json.error, /不在允许的主机白名单内/);
  });
  // 通配符不是合法白名单项：不能被用来一键放开任意主机。
  await withEnv({ ...BASE_ENV, SMTP_HOST: "evil.example.com", EMAIL_SMTP_ALLOWED_HOSTS: "*" }, async () => {
    const resp = await route.POST(
      makeRequest({
        body: GOOD_BODY,
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.5" },
      }),
    );
    assert.equal(resp.status, 503);
  });
  await withEnv(
    {
      ...BASE_ENV,
      SMTP_HOST: "smtp.example.org",
      EMAIL_SMTP_ALLOWED_HOSTS: "smtp.example.org, smtp.qq.com",
    },
    async () => {
      const resp = await route.POST(
        makeRequest({
          body: { ...GOOD_BODY, to_email: "not-an-email" },
          headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.6" },
        }),
      );
      // 已通过 host 白名单校验，走到收件人校验返回 400（而不是 503）。
      assert.equal(resp.status, 400);
      assert.match((await resp.json()).error, /invalid to_email/);
    },
  );
});

test("SMTP_PORT 白名单只允许 25/465/587；请求体端口被忽略", async () => {
  const route = loadRoute();
  await withEnv({ ...BASE_ENV, SMTP_PORT: "2525" }, async () => {
    const resp = await route.POST(
      makeRequest({ body: GOOD_BODY, headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.7" } }),
    );
    assert.equal(resp.status, 503);
    assert.match((await resp.json()).error, /端口白名单/);
  });
  await withEnv({ ...BASE_ENV, SMTP_PORT: "not-a-port" }, async () => {
    const resp = await route.POST(
      makeRequest({ body: GOOD_BODY, headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.8" } }),
    );
    assert.equal(resp.status, 503);
  });
  for (const port of ["587", "25"]) {
    await withEnv({ ...BASE_ENV, SMTP_PORT: port }, async () => {
      const resp = await route.POST(
        makeRequest({ body: GOOD_BODY, headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.9" } }),
      );
      assert.equal(resp.status, 400, `port ${port}`);
      assert.match((await resp.json()).error, /不支持的 SMTP 端口/);
    });
  }
  // 环境端口为 465 时，请求体里的 smtp_port=2525 不再生效（旧实现会用 body 端口）。
  await withEnv(BASE_ENV, async () => {
    const resp = await route.POST(
      makeRequest({
        body: { ...GOOD_BODY, to_email: "not-an-email", smtp_port: 2525 },
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.10" },
      }),
    );
    assert.equal(resp.status, 400);
    assert.match((await resp.json()).error, /invalid to_email/);
  });
});

test("to_email 拒绝 CRLF 与非法地址，错误文案不携带原始换行", async () => {
  const route = loadRoute();
  await withEnv(BASE_ENV, async () => {
    const cases = [
      "victim@example.com\r\nBcc: evil@example.com",
      "victim@example.com\nBcc: evil@example.com",
      "victim@example.com\r\n",
      "not-an-email",
      "a@b",
      "",
    ];
    for (const [index, to] of cases.entries()) {
      const resp = await route.POST(
        makeRequest({
          body: { ...GOOD_BODY, to_email: to },
          headers: {
            "x-api-key": "test-proxy-key",
            "x-forwarded-for": `198.51.100.${20 + index}`,
          },
        }),
      );
      assert.equal(resp.status, 400, JSON.stringify(to));
      const json = await resp.json();
      assert.match(json.error, /invalid to_email/);
      assert.doesNotMatch(json.error, /[\r\n]/, "错误文案不得回显未清洗的换行");
    }
  });
});

test("请求体超过 64KB 返回 413（Content-Length 快速拒绝 + 实际字节数兜底）", async () => {
  const route = loadRoute();
  await withEnv(BASE_ENV, async () => {
    const huge = { ...GOOD_BODY, text: "x".repeat(70 * 1024) };
    const byHeader = await route.POST(
      makeRequest({
        body: "{}",
        headers: {
          "x-api-key": "test-proxy-key",
          "x-forwarded-for": "198.51.100.40",
          "content-length": String(Buffer.byteLength(JSON.stringify(huge))),
        },
      }),
    );
    assert.equal(byHeader.status, 413);
    const byBytes = await route.POST(
      makeRequest({
        body: JSON.stringify(huge),
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.41" },
      }),
    );
    assert.equal(byBytes.status, 413);
    assert.match((await byBytes.json()).error, /请求体过大/);
  });
});

test("每 IP 10 次/分钟：第 11 次 429，其他 IP 不受影响，x-real-ip 优先", async () => {
  const route = loadRoute();
  await withEnv(BASE_ENV, async () => {
    const body = { ...GOOD_BODY, to_email: "not-an-email" };
    for (let i = 0; i < 10; i += 1) {
      const resp = await route.POST(
        makeRequest({
          body,
          headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "203.0.113.10" },
        }),
      );
      assert.equal(resp.status, 400, `request ${i + 1}`);
    }
    const limited = await route.POST(
      makeRequest({
        body,
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "203.0.113.10" },
      }),
    );
    assert.equal(limited.status, 429);
    assert.match((await limited.json()).error, /每个 IP 每分钟最多 10 次/);
    assert.ok(Number(limited.headers.get("retry-after")) >= 1);

    const otherIp = await route.POST(
      makeRequest({
        body,
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "203.0.113.11" },
      }),
    );
    assert.equal(otherIp.status, 400, "另一个 IP 不应被连带限流");

    // 伪造 X-Forwarded-For 无效：x-real-ip（平台写入）优先。
    const spoofed = await route.POST(
      makeRequest({
        body,
        headers: {
          "x-api-key": "test-proxy-key",
          "x-real-ip": "203.0.113.12",
          "x-forwarded-for": "203.0.113.10",
        },
      }),
    );
    assert.equal(spoofed.status, 400, "x-real-ip 与已限流 IP 不同，不应被挡");
  });
});

test("全局 60 次/分钟：跨 IP 第 61 次 429；401 请求不消耗全局额度", async () => {
  const route = loadRoute();
  await withEnv(BASE_ENV, async () => {
    const body = { ...GOOD_BODY, to_email: "not-an-email" };
    // 先打 60 次未授权请求（每 IP 仅 1 次）：全部 401，且不得占用全局额度。
    for (let i = 0; i < 60; i += 1) {
      const resp = await route.POST(
        makeRequest({
          body,
          headers: { "x-api-key": "bad-key", "x-forwarded-for": `10.9.0.${i + 1}` },
        }),
      );
      assert.equal(resp.status, 401, `unauthorized ${i + 1}`);
    }
    const firstValid = await route.POST(
      makeRequest({
        body,
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "10.9.1.1" },
      }),
    );
    assert.equal(firstValid.status, 400, "未授权流量不应打满全局额度");

    // 再用 6 个 IP 各 10 次合法请求打满全局 60 次（含刚消耗的 1 次 → 还需 59 次）。
    let sent = 1;
    for (let ip = 2; sent < 60; ip += 1) {
      const perIp = Math.min(10, 60 - sent);
      for (let i = 0; i < perIp; i += 1) {
        const resp = await route.POST(
          makeRequest({
            body,
            headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": `10.9.2.${ip}` },
          }),
        );
        assert.equal(resp.status, 400, `valid sent=${sent + 1}`);
        sent += 1;
      }
    }
    assert.equal(sent, 60);
    const globalLimited = await route.POST(
      makeRequest({
        body,
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "10.9.9.9" },
      }),
    );
    assert.equal(globalLimited.status, 429);
    assert.match((await globalLimited.json()).error, /全局每分钟最多 60 次/);
    assert.ok(Number(globalLimited.headers.get("retry-after")) >= 1);
  });
});

test("正常发信：凭据/主机取自代理环境变量，主题与发件人 CRLF 被折叠、无头注入", async () => {
  const transport = createFakeTransport();
  const route = loadRoute(transport);
  const body = {
    ...GOOD_BODY,
    // 旧后端仍会附带这些字段：代理侧必须忽略，不能覆盖环境变量。
    smtp_host: "evil.example.com",
    smtp_user: "attacker@evil.example.com",
    smtp_password: "attacker-password",
    smtp_port: 2525,
    subject: "Hello\r\nBcc: evil@example.com",
    smtp_from_name: "PM\r\nBcc: evil2@example.com",
  };
  const resp = await withEnv(BASE_ENV, () =>
    route.POST(
      makeRequest({
        body,
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.60" },
      }),
    ),
  );
  assert.equal(resp.status, 200);
  const json = await resp.json();
  assert.deepEqual(json, { success: true, code: 250 });

  // 连接参数来自环境变量，且走 465 隐式 TLS。
  assert.equal(transport.state.connects.length, 1);
  assert.equal(transport.state.connects[0].host, "smtp.163.com");
  assert.equal(transport.state.connects[0].port, 465);
  assert.equal(transport.state.user, "sender@163.com");
  assert.equal(transport.state.password, "auth-code");
  assert.equal(transport.state.mailFrom, "<sender@163.com>");
  assert.equal(transport.state.rcptTo, "<victim@example.com>");

  assert.equal(transport.state.data.length, 1);
  const raw = transport.state.data[0];
  const [headerBlock] = raw.split("\r\n\r\n");
  const headerLines = headerBlock.split("\r\n");
  // 不得出现被注入出来的独立邮件头。
  assert.equal(headerLines.some((line) => /^Bcc:/i.test(line)), false, raw);
  assert.equal(headerLines.some((line) => line.includes("\r") || line.includes("\n")), false);
  assert.ok(headerLines.includes("Subject: Hello Bcc: evil@example.com"), headerBlock);
  assert.ok(headerLines.includes("From: PM Bcc: evil2@example.com <sender@163.com>"), headerBlock);
  assert.ok(headerLines.includes("To: <victim@example.com>"), headerBlock);
});

test("非 ASCII 主题/发件人走 RFC 2047，且编码前已折叠 CRLF", async () => {
  const transport = createFakeTransport();
  const route = loadRoute(transport);
  const body = {
    ...GOOD_BODY,
    subject: "周报提醒\r\nX-Evil: 1",
    smtp_from_name: "周报助手\r\nX-Evil: 2",
  };
  const resp = await withEnv(BASE_ENV, () =>
    route.POST(
      makeRequest({
        body,
        headers: { "x-api-key": "test-proxy-key", "x-forwarded-for": "198.51.100.61" },
      }),
    ),
  );
  assert.equal(resp.status, 200);
  const raw = transport.state.data[0];
  const headerLines = raw.split("\r\n\r\n")[0].split("\r\n");
  assert.equal(headerLines.some((line) => /^X-Evil:/i.test(line)), false, raw);
  const subjectLine = headerLines.find((line) => line.startsWith("Subject: "));
  const fromLine = headerLines.find((line) => line.startsWith("From: "));
  assert.ok(subjectLine && fromLine, raw);
  assert.equal(decodeRfc2047(subjectLine.slice("Subject: ".length)), "周报提醒 X-Evil: 1");
  const fromDisplay = fromLine.slice("From: ".length, fromLine.lastIndexOf(" <"));
  assert.equal(decodeRfc2047(fromDisplay), "周报助手 X-Evil: 2");
  assert.ok(fromLine.endsWith(" <sender@163.com>"), fromLine);
});
