"""
backend/server_cloud.py
集团采购管理 - 微信小程序后端 API 服务 (云端部署版)
基于 Flask + SQLite，适配 Render 等云平台
"""

import sqlite3
import json
import math
import os
from functools import lru_cache
from flask import Flask, request, jsonify, g
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# 云端部署使用相对路径
DB_PATH = os.path.join(os.path.dirname(__file__), '集团采购数据.db')

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def rows_to_list(rows):
    return [dict(row) for row in rows]

def paginate(query_result, page, page_size):
    total = len(query_result)
    start = (page - 1) * page_size
    end = start + page_size
    return query_result[start:end], total


# ==================== 仪表板 ====================
@app.route('/api/dashboard')
def dashboard():
    db = get_db()
    cur = db.cursor()

    # 项目统计
    cur.execute('SELECT COUNT(*) as cnt FROM 项目信息')
    total_projects = cur.fetchone()['cnt']

    cur.execute("SELECT COUNT(*) as cnt FROM 项目信息 WHERE 状态 = '进行中'")
    active_projects = cur.fetchone()['cnt']

    # 合同统计
    cur.execute('SELECT COUNT(*) as cnt FROM 合同信息')
    total_contracts = cur.fetchone()['cnt']

    cur.execute('SELECT SUM(CAST(合同金额 AS REAL)) as s FROM 合同信息')
    total_contract_amount = cur.fetchone()['s'] or 0

    # 供应商统计
    cur.execute('SELECT COUNT(*) as cnt FROM 模具供应商')
    total_suppliers = cur.fetchone()['cnt']

    # 预算总额
    cur.execute("SELECT SUM(CAST(请购预算 AS REAL)) as s FROM 项目信息 WHERE 请购预算 != '/' AND 请购预算 IS NOT NULL")
    total_budget = cur.fetchone()['s'] or 0

    # 状态分布
    cur.execute("SELECT 状态, COUNT(*) as cnt FROM 项目信息 WHERE 状态 IS NOT NULL GROUP BY 状态 ORDER BY cnt DESC")
    status_dist = [{'status': r['状态'], 'count': r['cnt']} for r in cur.fetchall()]

    # 客户分布 TOP 10
    cur.execute("SELECT 客户, COUNT(*) as cnt FROM 项目信息 WHERE 客户 IS NOT NULL AND 客户 != '/' GROUP BY 客户 ORDER BY cnt DESC LIMIT 10")
    customer_top = [{'name': r['客户'], 'count': r['cnt']} for r in cur.fetchall()]

    # 生产地分布
    cur.execute("SELECT 生产地, COUNT(*) as cnt FROM 项目信息 WHERE 生产地 IS NOT NULL AND 生产地 != '/' GROUP BY 生产地 ORDER BY cnt DESC LIMIT 15")
    factory_dist = [{'name': r['生产地'], 'count': r['cnt']} for r in cur.fetchall()]

    # 最近项目（按定点日期倒序）
    cur.execute("""
        SELECT 项目编码, 项目名称, 状态, 客户, 车型, 项目经理, 定点日期
        FROM 项目信息
        WHERE 定点日期 IS NOT NULL AND 定点日期 != '/'
        ORDER BY 定点日期 DESC LIMIT 10
    """)
    recent_projects = rows_to_list(cur.fetchall())

    return jsonify({
        'totalProjects': total_projects,
        'activeProjects': active_projects,
        'totalContracts': total_contracts,
        'totalSuppliers': total_suppliers,
        'totalContractAmount': total_contract_amount,
        'totalPaidAmount': 0,
        'totalBudget': total_budget,
        'statusDist': status_dist,
        'customerTop': customer_top,
        'factoryDist': factory_dist,
        'recentProjects': recent_projects
    })


# ==================== 项目 ====================
@app.route('/api/projects')
def get_projects():
    db = get_db()
    cur = db.cursor()

    page = int(request.args.get('page', 1))
    page_size = int(request.args.get('pageSize', 20))
    keyword = request.args.get('keyword', '').strip()
    status = request.args.get('status', '').strip()
    category = request.args.get('category', '').strip()
    customer = request.args.get('customer', '').strip()
    location = request.args.get('location', '').strip()

    conditions = []
    params = []

    if keyword:
        conditions.append("(项目名称 LIKE ? OR 项目编码 LIKE ? OR 客户 LIKE ? OR 车型 LIKE ? OR 项目经理 LIKE ?)")
        kw = f'%{keyword}%'
        params += [kw, kw, kw, kw, kw]
    if status:
        conditions.append("状态 = ?")
        params.append(status)
    if category:
        conditions.append("类别 = ?")
        params.append(category)
    if customer:
        conditions.append("客户 = ?")
        params.append(customer)
    if location:
        conditions.append("生产地 = ?")
        params.append(location)

    where = 'WHERE ' + ' AND '.join(conditions) if conditions else ''
    cur.execute(f'SELECT COUNT(*) as cnt FROM 项目信息 {where}', params)
    total = cur.fetchone()['cnt']

    offset = (page - 1) * page_size
    cur.execute(f"""
        SELECT 项目编码, 项目名称, 状态, 类别, 客户, 车型, 生产地, 模具, 项目经理, 定点日期, 目标价
        FROM 项目信息 {where} ORDER BY 定点日期 DESC LIMIT ? OFFSET ?
    """, params + [page_size, offset])

    return jsonify({'list': rows_to_list(cur.fetchall()), 'total': total, 'page': page})


@app.route('/api/projects/options')
def project_options():
    db = get_db()
    cur = db.cursor()
    cur.execute("SELECT DISTINCT 客户 FROM 项目信息 WHERE 客户 IS NOT NULL AND 客户 != '/' ORDER BY 客户")
    customers = [r['客户'] for r in cur.fetchall()]
    cur.execute("SELECT DISTINCT 生产地 FROM 项目信息 WHERE 生产地 IS NOT NULL AND 生产地 != '/' ORDER BY 生产地")
    locations = [r['生产地'] for r in cur.fetchall()]
    return jsonify({'customers': customers, 'locations': locations})


@app.route('/api/projects/<path:code>')
def get_project_detail(code):
    db = get_db()
    cur = db.cursor()
    cur.execute('SELECT * FROM 项目信息 WHERE 项目编码 = ?', [code])
    row = cur.fetchone()
    if not row:
        return jsonify({'error': 'not found'}), 404
    return jsonify(dict(row))


# ==================== 合同 ====================
@app.route('/api/contracts')
def get_contracts():
    db = get_db()
    cur = db.cursor()
    page = int(request.args.get('page', 1))
    page_size = int(request.args.get('pageSize', 20))
    keyword = request.args.get('keyword', '').strip()
    supplier = request.args.get('supplier', '').strip()

    conditions = []
    params = []
    if keyword:
        conditions.append("(合同名称 LIKE ? OR 合同编码 LIKE ? OR 供应商 LIKE ?)")
        kw = f'%{keyword}%'
        params += [kw, kw, kw]
    if supplier:
        conditions.append("供应商 = ?")
        params.append(supplier)

    where = 'WHERE ' + ' AND '.join(conditions) if conditions else ''
    cur.execute(f'SELECT COUNT(*) as cnt FROM 合同信息 {where}', params)
    total = cur.fetchone()['cnt']

    offset = (page - 1) * page_size
    cur.execute(f"""
        SELECT 合同编码, 合同名称, 合同签订日期, 项目编码, 供应商, 付款公司, 合同金额, 付款方式, 付款完成度, 开票完成度
        FROM 合同信息 {where} ORDER BY 合同签订日期 DESC LIMIT ? OFFSET ?
    """, params + [page_size, offset])

    return jsonify({'list': rows_to_list(cur.fetchall()), 'total': total})


@app.route('/api/contracts/<path:code>')
def get_contract_detail(code):
    db = get_db()
    cur = db.cursor()
    cur.execute('SELECT * FROM 合同信息 WHERE 合同编码 = ?', [code])
    row = cur.fetchone()
    if not row:
        return jsonify({'error': 'not found'}), 404
    return jsonify(dict(row))


# ==================== 供应商 ====================
@app.route('/api/suppliers')
def get_suppliers():
    db = get_db()
    cur = db.cursor()
    page = int(request.args.get('page', 1))
    page_size = int(request.args.get('pageSize', 20))
    keyword = request.args.get('keyword', '').strip()
    mold_type = request.args.get('moldType', '').strip()
    status = request.args.get('status', '').strip()

    conditions = []
    params = []
    if keyword:
        conditions.append("(供应商名称 LIKE ? OR 供应商简称 LIKE ? OR 供应商编码 LIKE ?)")
        kw = f'%{keyword}%'
        params += [kw, kw, kw]
    if mold_type:
        conditions.append("模具类型 = ?")
        params.append(mold_type)
    if status:
        conditions.append("状态 = ?")
        params.append(status)

    where = 'WHERE ' + ' AND '.join(conditions) if conditions else ''
    cur.execute(f'SELECT COUNT(*) as cnt FROM 模具供应商 {where}', params)
    total = cur.fetchone()['cnt']

    offset = (page - 1) * page_size
    cur.execute(f"""
        SELECT 供应商简称, 供应商编码, 供应商名称, 地址, 模具类型, 模具性质, 状态, 高新企业, 体系认证, 适配英利子公司, 注册资本（万）
        FROM 模具供应商 {where} ORDER BY 供应商简称 LIMIT ? OFFSET ?
    """, params + [page_size, offset])

    return jsonify({'list': rows_to_list(cur.fetchall()), 'total': total})


@app.route('/api/suppliers/<path:name>')
def get_supplier_detail(name):
    db = get_db()
    cur = db.cursor()
    cur.execute('SELECT * FROM 模具供应商 WHERE 供应商简称 = ?', [name])
    row = cur.fetchone()
    if not row:
        return jsonify({'error': 'not found'}), 404
    return jsonify(dict(row))


# ==================== 模具 ====================
@app.route('/api/molds')
def get_molds():
    db = get_db()
    cur = db.cursor()
    page = int(request.args.get('page', 1))
    page_size = int(request.args.get('pageSize', 20))
    keyword = request.args.get('keyword', '').strip()
    nature = request.args.get('nature', '').strip()
    mold_type = request.args.get('type', '').strip()

    conditions = []
    params = []
    if keyword:
        conditions.append("(项目编码 LIKE ? OR 零件号 LIKE ? OR 定点供应商 LIKE ?)")
        kw = f'%{keyword}%'
        params += [kw, kw, kw]
    if nature:
        conditions.append("模具性质 = ?")
        params.append(nature)
    if mold_type:
        conditions.append("模具类型 LIKE ?")
        params.append(f'%{mold_type}%')

    where = 'WHERE ' + ' AND '.join(conditions) if conditions else ''
    cur.execute(f'SELECT COUNT(*) as cnt FROM 金属模具信息 {where}', params)
    total = cur.fetchone()['cnt']

    offset = (page - 1) * page_size
    cur.execute(f"""
        SELECT 序号, 项目编码, 零件号, 模具性质, 模具类型, 零件材料, 产品材料类别, 定点供应商, 定点未税价, 模长, 模宽, 模高, 模重
        FROM 金属模具信息 {where} ORDER BY 序号 DESC LIMIT ? OFFSET ?
    """, params + [page_size, offset])

    return jsonify({'list': rows_to_list(cur.fetchall()), 'total': total})


@app.route('/api/molds/<int:mold_id>')
def get_mold_detail(mold_id):
    db = get_db()
    cur = db.cursor()
    cur.execute('SELECT * FROM 金属模具信息 WHERE 序号 = ?', [mold_id])
    row = cur.fetchone()
    if not row:
        return jsonify({'error': 'not found'}), 404
    return jsonify(dict(row))


# ==================== 价格履历 ====================
@app.route('/api/price-history/<path:project_code>')
def get_price_history(project_code):
    db = get_db()
    cur = db.cursor()
    cur.execute('SELECT * FROM 价格履历 WHERE 项目编码 = ? ORDER BY 报价日期 DESC', [project_code])
    return jsonify(rows_to_list(cur.fetchall()))


# ==================== 供应商参与 ====================
@app.route('/api/supplier-participation/<path:project_code>')
def get_supplier_participation(project_code):
    db = get_db()
    cur = db.cursor()
    cur.execute('SELECT * FROM 供应商参与信息 WHERE 项目编码 = ?', [project_code])
    return jsonify(rows_to_list(cur.fetchall()))


# ==================== 全局搜索 ====================
@app.route('/api/search')
def global_search():
    db = get_db()
    cur = db.cursor()
    q = request.args.get('q', '').strip()
    if not q:
        return jsonify({'projects': [], 'contracts': [], 'suppliers': []})

    kw = f'%{q}%'

    cur.execute("""
        SELECT 项目编码, 项目名称, 状态, 客户, 车型 FROM 项目信息
        WHERE 项目名称 LIKE ? OR 项目编码 LIKE ? OR 客户 LIKE ? OR 车型 LIKE ?
        LIMIT 10
    """, [kw, kw, kw, kw])
    projects = rows_to_list(cur.fetchall())

    cur.execute("""
        SELECT 合同编码, 合同名称, 供应商 FROM 合同信息
        WHERE 合同名称 LIKE ? OR 合同编码 LIKE ? OR 供应商 LIKE ?
        LIMIT 10
    """, [kw, kw, kw])
    contracts = rows_to_list(cur.fetchall())

    cur.execute("""
        SELECT 供应商简称, 供应商名称, 模具类型, 供应商编码 FROM 模具供应商
        WHERE 供应商名称 LIKE ? OR 供应商简称 LIKE ?
        LIMIT 10
    """, [kw, kw])
    suppliers = rows_to_list(cur.fetchall())

    return jsonify({'projects': projects, 'contracts': contracts, 'suppliers': suppliers})


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f"🚀 集团采购管理 API 服务启动中...")
    print(f"📂 数据库: {DB_PATH}")
    print(f"🌐 访问地址: http://0.0.0.0:{port}")
    app.run(host='0.0.0.0', port=port, debug=False)
