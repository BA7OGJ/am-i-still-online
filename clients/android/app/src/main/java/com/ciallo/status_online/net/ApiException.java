package com.ciallo.status_online.net;

/** 上报 / 查询失败的结构化原因，供队列决定「丢弃 / 重试 / 重新配对」。 */
public class ApiException extends Exception {

    /** HTTP 状态码；0 表示还没拿到响应（网络、DNS、超时）。 */
    public final int httpStatus;
    /** 服务端错误码（如 {@code token_revoked} / {@code duplicate_seq}），可能为空。 */
    public final String code;
    public final int retryAfterSeconds;

    public ApiException(int httpStatus, String code, String message, int retryAfterSeconds) {
        super(message);
        this.httpStatus = httpStatus;
        this.code = code == null ? "" : code;
        this.retryAfterSeconds = retryAfterSeconds;
    }

    public boolean isNetworkError() {
        return httpStatus == 0;
    }
}
