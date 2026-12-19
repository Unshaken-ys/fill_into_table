from flask import Flask, render_template, request, redirect, url_for, session, send_file, jsonify
from io import BytesIO
import pymysql
import math
import os
from config  import DB_CONFIG
# from config_example import DB_CONFIG
from openpyxl import Workbook, load_workbook
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = 'decorator_train_secret_key'


# 数据库配置


PAGE_SIZE = 10

# 学生表查询字段与表头（保持一致）
STUDENT_COLUMNS = "student_id, student_name, college, gender, class_condition"
HEADERS = ['学号', '姓名', '学院', '性别','选课情况']


# ====== 数据库操作 ======
def db_query(sql, params=None):
    """执行查询并返回所有行"""
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall()


def db_query_one(sql, params=None):
    """执行查询并返回第一行"""
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchone()


def db_execute(sql, params=None):
    """执行写操作（增删改）并提交"""
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cursor:
            cursor.execute(sql, params)
            conn.commit()


# ====== 请求参数与分页工具 ======
def get_page():
    return request.args.get('page', 1, type=int)


def get_search_params():
    """统一获取学号/姓名/学院三个搜索条件"""
    return (
        request.args.get('student_id', '').strip(),
        request.args.get('student_name', '').strip(),
        request.args.get('college', '').strip(),
    )


def calc_total_page(total_count):
    return max(1, math.ceil(total_count / PAGE_SIZE))


def clamp_page(page, total_page):
    """边界防止页码越界"""
    return max(1, min(page, total_page))


# ====== 分页获取学生数据 ======
def get_user_by_page(page, page_size):
    offset = (page - 1) * page_size
    rows = db_query(
        f"SELECT {STUDENT_COLUMNS} FROM student LIMIT %s, %s",
        (offset, page_size)
    )
    return rows


# ====== 构造查询条件：学号/姓名/学院均模糊匹配 ======
def build_student_filter(student_id, student_name, college):
    conditions = []
    params = []
    if student_id:
        conditions.append("student_id LIKE %s")
        params.append(f'%{student_id}%')
    if student_name:
        conditions.append("student_name LIKE %s")
        params.append(f'%{student_name}%')
    if college:
        conditions.append("college LIKE %s")
        params.append(f'%{college}%')

    where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    return where_sql, params


# ====== Open with Live Server 入口 ======
# Live Server 打开 templates/xxx.html 时实际访问的是 /templates/xxx.html，
# 这里把模板文件名重定向到对应的 Flask 路由，由 Flask 渲染 Jinja2 模板。
LIVE_SERVER_TEMPLATE_ROUTES = {
    'welcome.html': '/',
    'index.html': '/student/list',
    'student_choose_class.html': '/student/choose_class',
    'student_insert.html': '/student/insert',
    'student_login.html': '/student/login',
    'student_register.html': '/student/register',
    'student_update.html': '/student/update',
    'mission_list.html': '/student/mission_list',
    'user_center.html': '/user/center',
}


@app.route('/templates/<path:filename>')
def live_server_entry(filename):
    target = LIVE_SERVER_TEMPLATE_ROUTES.get(filename)
    if not target:
        return "页面不存在", 404
    qs = request.query_string.decode('utf-8')
    return redirect(target + (('?' + qs) if qs else ''))


# ====== 起始欢迎界面 ======
@app.route('/')
def index():
    return render_template('welcome.html')


# ====== 学生列表（分页，需登录） ======
@app.route('/student/list')
def student_list():
    page = get_page()

    total_count = db_query_one("SELECT COUNT(*) FROM student")[0]
    total_page = calc_total_page(total_count)
    page = clamp_page(page, total_page)

    value_list = get_user_by_page(page, PAGE_SIZE)

    return render_template(
        'index.html',
        key_list=HEADERS,
        value_list=value_list,
        page=page,
        total_page=total_page
    )


# ====== 搜索 ======
@app.route('/student/search')
def student_search():
    student_id, student_name, college = get_search_params()
    page = get_page()

    # 至少输入一个搜索条件，否则直接回到学生列表
    if not student_id and not student_name and not college:
        return redirect('/student/list')

    # 动态拼接查询条件：学号/姓名/学院均模糊匹配
    where_sql, params = build_student_filter(student_id, student_name, college)

    total_count = db_query_one(f"SELECT COUNT(*) FROM student{where_sql}", params)[0]
    total_page = calc_total_page(total_count)
    page = clamp_page(page, total_page)

    offset = (page - 1) * PAGE_SIZE
    rows = db_query(
        f"SELECT {STUDENT_COLUMNS} FROM student{where_sql} LIMIT %s, %s",
        params + [offset, PAGE_SIZE]
    )

    message = f'找到 {total_count} 条记录' if total_count else '未找到匹配的学生'

    # 搜索结果直接渲染在 index 页面
    return render_template('index.html',
                           key_list=HEADERS, value_list=rows,
                           page=page, total_page=total_page, message=message,
                           student_id=student_id, student_name=student_name, college=college,
                           is_search=True)


# ====== 返回指定页面 ======
@app.route('/student/back')
def back_to_page():
    page = get_page()
    return redirect(f'/student/list?page={page}')


# ====== 删除 ======
@app.route('/student/delete')
def student_delete():
    student_id = request.args.get('id')
    page = get_page()

    db_execute("DELETE FROM student WHERE student_id = %s", (student_id,))

    return redirect(f'/student/list?page={page}')


# ====== 修改界面（GET） ======
@app.route('/student/update', methods=['GET'])
def student_update():
    student_id = request.args.get('id')
    page = get_page()

    if not student_id:
        return "缺少学生ID", 400

    student = db_query_one(
        f"SELECT {STUDENT_COLUMNS} FROM student WHERE student_id = %s",
        (student_id,)
    )

    if not student:
        return "学生不存在", 404

    return render_template('student_update.html', student=student, page=page)


# ====== 执行修改（POST） ======
@app.route('/student/update', methods=['POST'])
def student_update_post():
    # 优先从表单取（隐藏字段），兼容从 URL 参数取
    student_id = request.form.get('student_id') or request.args.get('id')
    page = get_page()

    student_name = request.form.get('student_name')
    college = request.form.get('college')
    gender = request.form.get('gender')

    db_execute(
        "UPDATE student SET student_name=%s, college=%s, gender=%s WHERE student_id=%s",
        (student_name, college, gender, student_id)
    )

    return redirect(f'/student/list?page={page}')


# ====== 新增界面（GET）======
@app.route('/student/insert', methods=['GET'])
def student_insert_page():
    page = get_page()

    rows = db_query("SELECT student_id FROM student")
    # 转成一维列表
    student_id_list = [row[0] for row in rows]

    return render_template('student_insert.html', page=page, student_id_list=student_id_list)


# ====== 执行新增（POST） ======
@app.route('/student/insert', methods=['POST'])
def student_insert():
    page = get_page()
    student_id = request.form.get('student_id')
    student_name = request.form.get('student_name')
    college = request.form.get('college')
    gender = request.form.get('gender')

    # 后端查重
    if db_query_one("SELECT 1 FROM student WHERE student_id = %s", (student_id,)):
        return "学号重复，无法新增！<a href='javascript:history.back()'>返回</a>"

    db_execute(
        "INSERT INTO student (student_id, student_name, college, gender) VALUES (%s, %s, %s, %s)",
        (student_id, student_name, college, gender)
    )

    return redirect(f'/student/list?page={page}')


# ====== 导出excel ======
@app.route('/student/to_excel')
def to_excel():
    # 文件名（表单为 GET 提交，参数在 URL 上）
    file_name = request.args.get('file_name', '').strip()

    # 搜索条件下发（在搜索页导出时携带，用于导出筛选结果）
    student_id, student_name, college = get_search_params()

    if not file_name:
        file_name = '学生列表.xlsx'
    if not file_name.endswith('.xlsx'):
        file_name += '.xlsx'

    # 仅保留纯文件名，防止路径穿越
    file_name = os.path.basename(file_name)

    where_sql, params = build_student_filter(student_id, student_name, college)

    rows = db_query(f"SELECT {STUDENT_COLUMNS} FROM student{where_sql}", params)

    # 用 openpyxl 生成 Excel 文件
    wb = Workbook()
    ws = wb.active
    ws.title = '学生列表'
    ws.append(HEADERS)
    for row in rows:
        ws.append(list(row))

    # 保存到本地 export 目录
    export_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'export')
    os.makedirs(export_dir, exist_ok=True)

    file_path = os.path.join(export_dir, file_name)
    wb.save(file_path)

    return f"导出成功！文件已写入：{file_path}<br><a href='javascript:history.back()'>返回</a>"


# ====== 学生选课系统（GET：选课界面） ======
# 课程一页全部展示，复选框多选；学生也可多选（?select_id=a&select_id=b）。
# 右侧学生勾选后点「确定选择」GET 刷新：单选时按中间表回显其已选课程，多选时课程留空。
# 跨页/跨搜索的已选学生靠隐藏域保留。
@app.route('/student/choose_class')
def choose_class():
    # 左侧：全部课程（课程编号、课程名称）
    courses = db_query("SELECT course_id, course_name FROM course ORDER BY course_id")

    # 右侧：学生列表（学号、姓名、学院）—— 支持模糊查询 + 分页
    student_id, student_name, college = get_search_params()
    where_sql, params = build_student_filter(student_id, student_name, college)

    student_page = request.args.get('student_page', 1, type=int)
    student_total = db_query_one(
        f"SELECT COUNT(*) FROM student{where_sql}", params)[0]
    student_total_page = calc_total_page(student_total)
    student_page = clamp_page(student_page, student_total_page)
    student_offset = (student_page - 1) * PAGE_SIZE
    students = db_query(
        f"SELECT student_id, student_name, college FROM student{where_sql} "
        f"ORDER BY student_id LIMIT %s, %s",
        params + [student_offset, PAGE_SIZE]
    )

    # 当前选课学生：支持多选（?select_id=a&select_id=b），去重保序
    select_ids = list(dict.fromkeys(
        s.strip() for s in request.args.getlist('select_id') if s.strip()
    ))
    select_set = set(select_ids)

    # 回显勾选状态：仅选中一名学生时，按其已选课程回显
    selected_course_ids = []
    if len(select_ids) == 1:
        selected_course_ids = [row[0] for row in db_query(
            "SELECT course_id FROM student_course WHERE student_id = %s ORDER BY course_id",
            (select_ids[0],)
        )]

    # 当前页学生学号：用于「全选本页」链接与跨页隐藏域判断
    page_student_ids = [s[0] for s in students]
    page_all_select_ids = list(dict.fromkeys(select_ids + page_student_ids))

    # 跨页已选学生：当前页之外的选中项用隐藏域保留，翻页/搜索后不丢失
    hidden_select_ids = [sid for sid in select_ids if sid not in set(page_student_ids)]

    message = request.args.get('msg', '').strip()
    search_message = f'找到 {student_total} 条学生记录' if (student_id or student_name or college) else ''

    return render_template(
        'student_choose_class.html',
        courses=courses,
        students=students,
        selected_course_ids=selected_course_ids,
        select_ids=select_ids,
        select_set=select_set,
        page_all_select_ids=page_all_select_ids,
        hidden_select_ids=hidden_select_ids,
        message=message,
        student_id=student_id,
        student_name=student_name,
        college=college,
        search_message=search_message,
        student_page=student_page,
        student_total_page=student_total_page,
    )


# ====== 学生选课系统（POST：保存选课结果） ======
# 学生可多选：复选框 + 跨页隐藏域都以 student_id 为名提交，用 getlist 收取。
# 单选一名学生时全量替换（可退课）；多选学生时批量添加（INSERT IGNORE 跳过已选，
# 不影响各生已有选课）。
@app.route('/student/choose_class/submit', methods=['POST'])
def choose_class_submit():
    student_ids = list(dict.fromkeys(
        s.strip() for s in request.form.getlist('student_id') if s.strip()
    ))
    course_ids = request.form.getlist('course_ids')  # 复选框：勾选的全部课程编号

    if not student_ids:
        return redirect(url_for('choose_class', msg='请先勾选至少一名学生'))

    # 过滤掉不存在的学号
    valid_student_ids = [
        sid for sid in student_ids
        if db_query_one("SELECT 1 FROM student WHERE student_id = %s", (sid,))
    ]
    if not valid_student_ids:
        return redirect(url_for('choose_class', msg='学生不存在'))

    # 过滤掉不存在的课程编号，顺手去重
    valid_course_ids = []
    for cid in dict.fromkeys(course_ids):
        if db_query_one("SELECT 1 FROM course WHERE course_id = %s", (cid,)):
            valid_course_ids.append(cid)

    if len(valid_student_ids) == 1:
        # 单选：全量替换——先删掉该学生的所有选课记录，再把本次勾选的插回去
        sid = valid_student_ids[0]
        db_execute("DELETE FROM student_course WHERE student_id = %s", (sid,))
        for cid in valid_course_ids:
            db_execute(
                "INSERT INTO student_course (student_id, course_id) VALUES (%s, %s)",
                (sid, cid)
            )

        # 回写选课状态：有课程为「已选课」，全部退掉则恢复「未选课」
        db_execute(
            "UPDATE student SET class_condition = %s WHERE student_id = %s",
            ('已选课' if valid_course_ids else '未选课', sid)
        )
        msg = f'选课已保存：共选 {len(valid_course_ids)} 门课程'
    else:
        # 多选：批量添加——联合主键冲突时跳过，学生已选的课程不受影响
        for sid in valid_student_ids:
            for cid in valid_course_ids:
                db_execute(
                    "INSERT IGNORE INTO student_course (student_id, course_id) VALUES (%s, %s)",
                    (sid, cid)
                )

        if valid_course_ids:
            # 触发器已把新增记录的学生置为「已选课」，此处兜底回写
            placeholders = ','.join(['%s'] * len(valid_student_ids))
            db_execute(
                f"UPDATE student SET class_condition = '已选课' "
                f"WHERE student_id IN ({placeholders})",
                valid_student_ids
            )
            msg = (f'批量选课完成：已为 {len(valid_student_ids)} 名学生添加 '
                   f'{len(valid_course_ids)} 门课程（已选的自动跳过）')
        else:
            msg = f'未勾选课程，{len(valid_student_ids)} 名学生的选课未做修改'

    # 回到提交前所在的学生分页/搜索条件；select_id 传列表，选中状态全部保留
    return redirect(url_for(
        'choose_class',
        select_id=valid_student_ids,
        msg=msg,
        student_page=request.form.get('student_page', 1, type=int),
        student_id=request.form.get('q_student_id', '').strip(),
        student_name=request.form.get('q_student_name', '').strip(),
        college=request.form.get('q_college', '').strip(),
    ))
# ====== 用户登录 ======
@app.route('/student/login', methods=['GET', 'POST'])
def student_login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        # 先按管理员账号校验
        row = db_query_one("SELECT password_hash FROM admin WHERE username = %s", (username,))
        if row and check_password_hash(row[0], password):
            session.clear()
            session['username'] = username
            session['user_role'] = 'admin'
            session['admin'] = username
            return redirect('/')

        # 再按学生账号（student_nick_name）校验
        row = db_query_one("SELECT student_pwd FROM student WHERE student_nick_name = %s", (username,))
        if row and row[0] and check_password_hash(row[0], password):
            session.clear()
            session['username'] = username
            session['user_role'] = 'student'
            session['student'] = username
            return redirect('/')

        return render_template('student_login.html', message='账号或密码错误', success=False)

    message = request.args.get('message', '')
    return render_template('student_login.html', message=message, success=bool(message))


# ====== 用户注册 ======
@app.route('/student/register', methods=['GET', 'POST'])
def student_register():
    # 接受信息
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        real_name = request.form.get('real_name', '').strip()
        role = request.form.get('role', '')
        password = request.form.get('password', '')
        password2 = request.form.get('password2', '')
        student_id = request.form.get('student_id', '').strip()
        college = request.form.get('college', '').strip()
        student_gender = request.form.get('student_gender', '')

        
        # 检查用户信息是否合规
        err_msg = None
        if not username or not password:
            err_msg = '账号和密码不能为空'
        elif password != password2:
            err_msg = '两次输入的密码不一致'
        elif role not in ('admin', 'student'):
            err_msg = '请选择用户身份'
        elif role == 'student' and not student_id:
            err_msg = '学号不能为空'
        elif db_query_one("SELECT 1 FROM admin WHERE username = %s", (username,)) or \
                db_query_one("SELECT 1 FROM student WHERE student_nick_name = %s", (username,)):
            err_msg = '账号已存在'
        elif role == 'student' and db_query_one("SELECT 1 FROM student WHERE student_id = %s", (student_id,)):
            err_msg = '学号已存在'

        if err_msg:
            return render_template('student_register.html', message=err_msg)

        pwd_hash = generate_password_hash(password)
        if role == 'admin':
            db_execute(
                "INSERT INTO admin (username, real_name, password_hash) VALUES (%s, %s, %s)",
                (username, real_name, pwd_hash)
            )
        else:
            db_execute(
                "INSERT INTO student (student_id, student_name, college, gender, student_pwd, student_nick_name) VALUES (%s, %s, %s, %s, %s, %s)",
                (student_id, real_name, college, student_gender, pwd_hash, username)
            )
        return redirect(url_for('student_login', message='注册成功，请登录', user_role=role))

    return render_template('student_register.html')

# ====== 导入信息（Excel 批量导入学生） ======
# 首行为表头（学号、姓名、学院、性别），第二行起为数据；选课情况由系统维护

#处理
def _cell_to_str(value):
    """把 Excel 单元格值转成去空格的字符串；数字学号（如 1.0）转成 '1'。"""
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


@app.route('/student/import', methods=['POST'])
def student_import():
    f = request.files.get('uploadFile')

    if not f or not f.filename or not f.filename.endswith('.xlsx'):
        return "请选择 .xlsx 格式文件！<a href='javascript:history.back()'>返回</a>"

    try:
        wb = load_workbook(f, read_only=True, data_only=True)
    except Exception:
        return "Excel 文件解析失败！<a href='javascript:history.back()'>返回</a>"

    # 逐行导入：学号为空或已存在的行直接跳过
    success = 0
    skip = 0
    for row in wb.active.iter_rows(min_row=2, values_only=True):
        cells = (list(row) + [None] * 4)[:4]
        student_id, student_name, college, gender = (_cell_to_str(v) for v in cells)

        if not student_id or db_query_one(
                "SELECT 1 FROM student WHERE student_id = %s", (student_id,)):
            skip += 1
            continue

        db_execute(
            "INSERT INTO student (student_id, student_name, college, gender) "
            "VALUES (%s, %s, %s, %s)",
            (student_id, student_name, college, gender)
        )
        success += 1

    wb.close()
    return f"导入完成：成功 {success} 条，跳过 {skip} 条（空行或学号重复）。" \
           f"<br><a href='javascript:history.back()'>返回</a>"





# ====== 任务清单 ======
# GET：把当前管理员的任务从 todo_task 读出来渲染；
# POST：前端把整份清单发过来，全量替换（先删后插），保持页面顺序。
@app.route('/student/mission_list', methods=['GET', 'POST'])
def mission_list():
    username = session.get('username')
    if not username:
        return redirect('/student/login')

    if request.method == 'POST':
        data = request.get_json(silent=True) 
        db_execute("DELETE FROM todo_task WHERE username = %s", (username,))

        count = 0
        for mission in data.get('missions', []):
            text = str(mission.get('text', '')).strip()[:200]
            if not text:
                continue
            db_execute(
                "INSERT INTO todo_task (username, task_text, is_finished) VALUES (%s, %s, %s)",
                (username, text, 1 if mission.get('checked') else 0)
            )
            count += 1

        return jsonify({'ok': True, 'count': count})

    rows = db_query(
        "SELECT task_text, is_finished FROM todo_task WHERE username = %s ORDER BY task_id",
        (username,)
    )
    tasks = [{'text': row[0], 'checked': bool(row[1])} for row in rows]

    return render_template('mission_list.html', tasks=tasks)


# ====== 用户中心 ======
@app.route('/user/center')
def user_center():
    if not session.get('username'):
        return redirect('/student/login')
    message = request.args.get('message', '')
    return render_template('user_center.html', message=message)


# ====== 删除当前账户 ======
@app.route('/user/del')
def user_delete():
    username = session.get('username')
    role = session.get('user_role')
    if not username:
        return redirect('/student/login')

    if request.args.get('ok') == '1':
        if role == 'admin':
            db_execute("DELETE FROM admin WHERE username = %s", (username,))
        else:
            db_execute("DELETE FROM student WHERE student_nick_name = %s", (username,))
        session.clear()
        return redirect('/')
    else:
        #弹出确认
        return     '''
        <script>
            if(confirm('即将删除用户，确认继续吗？')){
                location.href = "/user/del?ok=1";
            }else{
                location.href = "/user/center";
            }
        </script>
        '''

# ====== 退出登录 ======
@app.route('/user/logout')
@app.route('/student/logout')
def student_logout():
    
    if request.args.get('ok') == '1':
       session.clear()
       return redirect('/')
    else:
        #弹出确认
        return     '''
        <script>
            if(confirm('即将退出登录，确认继续吗？')){
                location.href = "/user/logout?ok=1";
            }else{
                location.href = "/user/center";
            }
        </script>
        '''






if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
