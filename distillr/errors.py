class UserError(Exception):
    """可直接展示给用户、不得包含密钥或服务响应原文的错误。"""
