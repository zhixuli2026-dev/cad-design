import { ArrowUpRight, ChevronRight } from 'lucide-react'
import type { Focus } from './PracticeView'
import { angularBound, marginBound } from './practiceData'
import type { Board, Component, Diameter, Selection, Topic } from './stationReview'
import { components, impactOf } from './stationReview'

const short = (n: number) => n.toFixed(3)
const phases = { bearing: '贴合极限', seat: '座旁极限', nominal: '公称', outside: '外侧极限' }

type Props = {
  board: Board
  conditions: Selection
  topic: Topic
  dia: Diameter
  part?: Component
  live: boolean
  view: Focus
  impact: boolean
  show: (t: Topic, d?: Diameter, f?: Focus) => void
}

function Feature({ name, detail, onClick }: { name: string; detail: string; onClick: () => void }) {
  return (
    <button className="sr-feature" onClick={onClick}>
      <b>{name}</b>
      <span>{detail}</span>
      <ChevronRight size={15} />
    </button>
  )
}

export function Answer({ board, conditions, topic, dia, part, live, view, impact, show }: Props) {
  const { microns, pitch } = conditions
  const { current, proposal, common, affected } = board.sections[microns]
  const limited = affected.length > 0
  const { choice, history } = board.variants[pitch]
  const proof = history.state === 'reference' ? history : null
  const point = view === 'P02' ? 'P02' : 'P01'
  const prev = board.variants[22],
    next = board.variants[21]
  const contactDrop =
    prev.history.state === 'reference' && next.history.state === 'reference'
      ? prev.history.contact - next.history.contact
      : null
  const title = part
    ? components[part]
    : {
        all: '两种规格都能检测吗？',
        support: '支承与轴心高度',
        holes: '改孔距会影响什么？',
        access: '工具能从下方装入吗？',
        measure: '测线与量程',
        open: '投产前还缺什么？',
      }[topic]
  const interval = current[dia]
  const inspect = proposal?.[dia]
  const seatLink =
    '?station=1&shaft=' + dia + '&microns=' + microns + (location.search.includes('cpu') ? '&cpu' : '')
  const summary = (
    <p>
      比较 22 和 21 mm 孔距时，工具都取 13 mm。每个孔向中心移 0.5 mm，安装件减料{' '}
      {next.choice.saved.toFixed(2)} mm³，转角上界增加 {short(next.choice.play - prev.choice.play)}°。
    </p>
  )
  return (
    <>
      <h2>{title}</h2>
      {part && impact && (
        <div className="sr-impact">
          <b>变更前先核对</b>
          <p>{impactOf(part, pitch)}</p>
        </div>
      )}
      {topic === 'all' && (
        <>
          <p>
            {limited
              ? 'Ø32 的轴高上限越界，先核对支承条件。Ø20 的截面仍满足。'
              : '两种轴件都满足支承截面要求。'}{' '}
            只有 Ø32 有工位三维模型，Ø20 缺装入和测量依据。两者都还不能承诺检测精度。
          </p>
          <div className="sr-seats">
            <div>
              <span>轴径</span>
              <span>轴高余量</span>
              <span>整站依据</span>
            </div>
            {([20, 32] as const).map((d) => {
              const s = current[d]
              return (
                <button
                  key={d}
                  onClick={() => show('support', d)}
                  aria-label={'查看 Ø' + d + ' 支承依据'}
                >
                  <b>Ø{d}</b>
                  <strong className={s.ok ? 'sr-good' : 'sr-problem'}>
                    {s.ok ? '' : '超出 '}
                    {short(Math.abs(s.margin) * 1000)} μm
                  </strong>
                  <span>
                    {d === 20 ? '仅截面' : live ? '局部已复验' : proof ? '历史待复验' : '缺记录'}
                  </span>
                  <ChevronRight size={14} />
                </button>
              )
            })}
          </div>
          {impact && summary}
          <h3>从功能追到零件</h3>
          <Feature
            name="固定接口"
            detail={'孔距 ' + pitch + ' mm · ' + (pitch === 21 ? '核对减料影响' : '比较改孔距')}
            onClick={() => show('holes')}
          />
          <Feature
            name="装入与避让"
            detail={'短工具 · 预估净距 ' + choice.room + ' mm'}
            onClick={() => show('access')}
          />
          <Feature
            name="外圆测量"
            detail={proof ? 'P02 量程余量更小' : 'P01、P02 缺依据'}
            onClick={() => show('measure')}
          />
          <Feature name="责任与未决" detail="材料、制造、计量与控制" onClick={() => show('open')} />
        </>
      )}
      {topic === 'support' && (
        <>
          <p>
            共用 110° 支承，按批次换座。工件靠自重落座，轴沿 Y，考察 Y = 0 的刚性正圆截面。轴径 ±0.10
            mm，半角 ±0.020°。
          </p>
          <div className="sr-switch">
            {([20, 32] as const).map((d) => (
              <button key={d} aria-pressed={dia === d} onClick={() => show('support', d)}>
                Ø{d} 支承
              </button>
            ))}
          </div>
          <h3 className={interval.ok ? 'sr-good' : 'sr-problem'}>
            Ø{dia} · {interval.reason}，{interval.ok ? '余量' : '超出'}{' '}
            {short(Math.abs(interval.margin) * 1000)} μm
          </h3>
          <dl>
            <dt>理论交线高</dt>
            <dd>
              {interval.height.toFixed(2)} ± {(microns / 1000).toFixed(3)} mm
            </dd>
            <dt>轴高极限</dt>
            <dd>
              {interval.zMin.toFixed(6)} – {interval.zMax.toFixed(6)}
            </dd>
            <dt>接触横距</dt>
            <dd>
              {interval.xMin.toFixed(5)} – {interval.xMax.toFixed(5)}
            </dd>
          </dl>
          <p>
            要求轴高 59.90–60.10 mm，横距 5.50–12.00 mm。依据任务书第一、二次委托与
            RULE-0006，重算八个极限组合。
          </p>
          {dia === 20 ? (
            <p className="sr-problem">
              Ø20 缺对应工位的测点和换型装卸证据。请补工件长度与检测头布置。左侧保持 Ø32，不能代用。
            </p>
          ) : (
            <p>当前 Ø32 总装仅代表给定支承。轴向限位、装卸和测量重复性需另验。</p>
          )}
          {!interval.ok && inspect && !common.length && (
            <p>
              现有角度没有满足两种轴件的共角方案。若允许分角，可试 {inspect.angle}°、交线高{' '}
              {inspect.height.toFixed(2)} mm。需另核防错和接口。
            </p>
          )}
          <a className="sr-more" href={seatLink} target="_blank" rel="noreferrer">
            打开 Ø{dia} 截面试算 <ArrowUpRight size={15} />
          </a>
        </>
      )}
      {topic === 'holes' && (
        <>
          {summary}
          <table>
            <caption>孔组 P6 · 按相同工具比较</caption>
            <thead>
              <tr>
                <th>核对量</th>
                <th>22 mm</th>
                <th>21 mm</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <th>孔心 Y / mm</th>
                <td>±11</td>
                <td>±10.5</td>
              </tr>
              <tr>
                <th>板宽 / mm</th>
                <td>{prev.choice.span}</td>
                <td>{next.choice.span}</td>
              </tr>
              <tr>
                <th>转角上界</th>
                <td>{angularBound(prev.choice.play)}°</td>
                <td>{angularBound(next.choice.play)}°</td>
              </tr>
              <tr>
                <th>历史贴合 / mm²</th>
                {[prev, next].map((v) => (
                  <td key={v.choice.pitch}>
                    {v.history.state === 'reference' ? short(v.history.contact) : '缺证据'}
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
          <p>
            基座与安装件要成对改孔。上界仍低于 1.5°，
            {contactDrop !== null ? '贴合面积减少 ' + contactDrop.toFixed(2) + ' mm²，' : ''}
            应重验两处紧固、测量姿态和借孔工具。若 B7 仍用作临时导向，−Y
            孔心已移位，不能沿用原来的窗口结论。
          </p>
          {part?.startsWith('fastener') && (
            <p>
              当前紧固件轴心 X = {choice.axis}，Y = {part === 'fastener0' ? -pitch / 2 : pitch / 2}{' '}
              mm。螺纹啮合与预紧未核。
            </p>
          )}
          <p>
            支承角、轴心截面、检测头与邻件 H
            的位置不随孔距改变。减料量按几何体积比较，材料牌号和单价未知。
          </p>
          <button className="sr-more" onClick={() => show('access')}>
            追到工具与底部净距 <ChevronRight size={15} />
          </button>
        </>
      )}
      {topic === 'access' && (
        <>
          <p>
            工具沿 +Z 装入。净深 30 mm，导入行程及紧固件共占 16 mm。原工具长 16 mm，起点侵入 2 mm。换用
            13 mm，预估能留 {choice.room} mm，要求至少 0.5 mm。
          </p>
          <h3>装配 A6 与配套 F2</h3>
          {proof && (
            <p>
              {live ? '本次' : '历史'}重建的两处最小净距 {proof.room.toFixed(2)} mm。紧固孔位在总装 X ={' '}
              {choice.axis} mm、Y = ±{pitch / 2} mm，沿 Z 安装 14 mm。
            </p>
          )}
          <p>
            机械组需确认短工具实物、扭矩和握持空间。装入工具的扫掠不能代替导向销、整件换型和人员操作检查。
          </p>
          <button className="sr-more" onClick={() => show('holes')}>
            比较两组固定孔 <ChevronRight size={15} />
          </button>
        </>
      )}
      {topic === 'measure' && (
        <>
          <p>
            M12 将两个测点分给 A 工位，沿 −X 看 Ø32 外圆。检测头与邻件 H 均锁定，安装件必须让出两条通道。
          </p>
          <div className="sr-switch">
            {(['P01', 'P02'] as const).map((code) => (
              <button key={code} aria-pressed={point === code} onClick={() => show('measure', 32, code)}>
                {code}
              </button>
            ))}
          </div>
          {proof && (
            <>
              <h3>
                {proof.rays[point].source} · {live ? '本次复验' : '历史结果'}
              </h3>
              <p>
                四种尺寸工况中，最小量程余量出现在
                {phases[proof.rays[point].condition as keyof typeof phases]}。距离{' '}
                {proof.rays[point].distance.toFixed(5)} mm，余量至少 {marginBound([proof.rays[point]])}{' '}
                mm。
              </p>
              <dl>
                {(['P01', 'P02'] as const).map((key) => (
                  <div key={key}>
                    <dt>{key} 下界</dt>
                    <dd>{marginBound([proof.rays[key]])} mm</dd>
                  </div>
                ))}
              </dl>
            </>
          )}
          <p>
            测线可达不能保证精度。请量测组核对转角误差、标定、重复性与判废准则。Ø20
            的测量任务尚无对应布置。
          </p>
        </>
      )}
      {topic === 'open' && (
        <>
          <p>按原型任务书拟议分工。实际负责人及会签状态未提供。</p>
          <h3>机械组 · 支承、安装与换型</h3>
          <p>
            两种轴件分用支承座。安装件与基座分件紧固，检测头和基座位置受保护。缺材料、加工与检验基准确认，需补强度、预紧、换型防错及重复定位试验。
          </p>
          <h3>量测组 · 检测头与判废</h3>
          <p>优先补齐 Ø20 的测点、工件长度与装卸边界。Ø32 须核对姿态对示值的影响。</p>
          <h3>控制组 · 动作与故障</h3>
          <p>装入到位、锁紧和测量许可的握手与异常退出未定义。节拍、实物验收和生产放行均待核。</p>
        </>
      )}
    </>
  )
}
