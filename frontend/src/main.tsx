import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom';
import Layout from './components/Layout';
import Approvals from './pages/Approvals';
import Dashboard from './pages/Dashboard';
import { ClockPage } from './pages/Demo';
import Inquiries from './pages/Inquiries';
import Login from './pages/Login';
import { Products, Returns, ShippingToday } from './pages/Ops';
import { OrderDetail, Orders } from './pages/Orders';
import Customer from './pages/Customer';
import Compare from './pages/Compare';
import { StoreProvider, useStore } from './store';
import './styles.css';

// 로그인하지 않았으면 로그인 화면으로. 레이아웃(셀러 비서 패널 포함)은 화면을 옮겨도 그대로 남는다.
function Private() {
  const { user } = useStore();
  if (!user) return <Navigate to="/login" replace />;
  return <Layout><Outlet /></Layout>;
}

// 주소 구조: `/` = 고객센터, `/admin` = 관리자 사이트(basename). 둘은 서로 다른 라우터라 관리자 안의 링크는 `/dashboard` 처럼 그대로 쓰고 실제 주소엔 /admin 이 붙는다.
const IS_ADMIN = location.pathname === '/admin' || location.pathname.startsWith('/admin/');

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {IS_ADMIN ? (
      <BrowserRouter basename="/admin">
        <StoreProvider>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route element={<Private />}>
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/inquiries" element={<Inquiries />} />
              <Route path="/approvals" element={<Approvals />} />
              <Route path="/orders" element={<Orders />} />
              <Route path="/orders/:no" element={<OrderDetail />} />
              <Route path="/shipping-today" element={<ShippingToday />} />
              <Route path="/returns" element={<Returns />} />
              <Route path="/products" element={<Products />} />
              <Route path="/clock" element={<ClockPage />} />
              <Route path="/compare" element={<Compare />} />
            </Route>
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </StoreProvider>
      </BrowserRouter>
    ) : (
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Customer />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    )}
  </StrictMode>,
);
