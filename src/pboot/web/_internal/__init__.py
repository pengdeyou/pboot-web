"""框架内部实现，不属于公开 API。

``pboot`` 根目录下的模块都是公开路径：要么与 Flask 的模块名对位
（``core.config``、``core.globals``、``core.blueprints`` …），要么与
FastAPI/PbootApp 对位（``core.routing``、``core.responses`` …）。
两者都是要长期承诺的导入契约。

除此之外的实现细节都放在这里。这里的东西可以在任何小版本里改名、拆分、
合并，不构成兼容承诺；只有 ``web/__init__.py`` 导出的名字和根目录模块
是公开面。
"""
